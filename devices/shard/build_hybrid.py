"""Build the original SHARD spectral-gain hybrid device from local sources."""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path
import sys
from devices.common import source_shell


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


from devices.common import panel_helpers as lab  # noqa: E402
h = lab.helpers
v, obj, field = lab.value, lab.obj, lab.field

NAME = "SHARD"
UUID = "87e5578c-ea2d-554c-9a8a-262416bf9833"
WIDTH, HEIGHT = 196, 53
PLOT_X, PLOT_Y, PLOT_WIDTH, PLOT_HEIGHT = 44, 4, 149, 45
SPLITS = (3, 7, 15, 31, 63)
SEGMENT_SIZES = {3: (3,), 7: (7,), 15: (8, 7), 31: (12, 12, 7), 63: (12, 12, 12, 12, 8, 7)}


def compiled_ports(binary: bytes) -> tuple[str, dict[bool, list[dict]]]:
    ast = lab.decompile_nitrobin(binary)
    component = next((item for item in ast.children[0] if item.kind == "ComponentDeclaration"), None)
    if component is None:
        raise AssertionError("compiled source does not contain one component")
    ports: dict[bool, list[dict]] = {True: [], False: []}
    for declaration in component.children[1]:
        if declaration.kind != "PortDeclaration":
            continue
        port_type, name = declaration.children[:2]
        is_input = port_type.kind.startswith("Input")
        kind = {"Audio": 1, "Event": 2, "Value": 3}[
            port_type.kind.removeprefix("Input").removeprefix("Output").removesuffix("PortType")
        ]
        data_type = port_type.children[0]
        channels = 2 if data_type is None else 1
        if data_type is not None and data_type.kind == "VectorType":
            scalar, length = data_type.children
            channels, data_type = length.children[1], scalar
        scalar = "Float32Type" if data_type is None else data_type.kind
        event_type = {"Float32Type": "f32", "VoidType": "void"}.get(scalar, "") if kind == 2 else ""
        ports[is_input].append({
            "name#8557": name,
            "channel_count#8559": channels,
            "index#8560": len(ports[is_input]),
            "kind#8561": kind,
            "is_input#8562": is_input,
            "is_double_precision#10071": False,
            "event_size#8565": 4 if event_type == "f32" else 0,
            "event_type#8566": event_type,
        })
    return component.children[0], ports


def configure_nitro(component: dict, binary: bytes, port_templates: list[dict]) -> str:
    name, ports = compiled_ports(binary)
    field(component, "code_storage#10421", list(b"\0" + binary))
    field(component, "is_code_storage_binary_ast#14616", True)
    field(component, "use_code_path#11360", False)
    field(component, "code_path#11357", "")
    for is_input, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
        entries = []
        for specification in ports[is_input]:
            candidates = [item for item in port_templates if item["fields"]["kind#8561"]["value"] == specification["kind#8561"]]
            exact = [item for item in candidates if item["fields"]["channel_count#8559"]["value"] == specification["channel_count#8559"]]
            if exact:
                candidates = exact
            if not candidates and specification["kind#8561"] == 2:
                candidates = port_templates
            if not candidates:
                raise AssertionError(f"no reviewed port template for {name}:{specification}")
            port = copy.deepcopy(candidates[0])
            for key_name, expected in specification.items():
                field(port, key_name, expected)
            entries.append({"Object": port})
        field(component, key, entries)
    return name


def configure_decimal(component: dict, name: str, preset: str, minimum: float, maximum: float,
                      default: float, *, domain: int, unit: int, origin: int, step: float) -> None:
    field(component, "preset_identifier#701", preset)
    field(component, "name#374", name)
    field(component, "short_name#821", name)
    field(component, "value#712", default)
    value_type = component["fields"]["value_type#702"]["value"]
    for key, value in (
        ("min#292", minimum), ("max#293", maximum), ("default_value#891", default),
        ("domain#294", domain), ("engine_domain#295", domain), ("value_origin#3014", origin),
        ("pixel_step_size#1988", step), ("unit#296", unit), ("parameter_smoothing#4433", True),
        ("allow_automation_curves#4434", True),
    ):
        field(value_type, key, value)
    field(component, "allow_automation#7489", True)
    field(component, "allow_modulation#7490", True)


def configure_split(component: dict) -> None:
    field(component, "preset_identifier#701", "SPLIT")
    field(component, "name#374", "Split")
    field(component, "short_name#821", "Split")
    field(component, "value#457", 15)
    value_type = component["fields"]["value_type#702"]["value"]
    items = value_type["fields"]["items#393"]["value"]
    if len(items) < len(SPLITS):
        raise AssertionError("reviewed indexed template has too few items")
    del items[len(SPLITS):]
    for entry, split in zip(items, SPLITS):
        item = entry["Object"]
        field(item, "id#650", split)
        field(item, "name#651", str(split))
        if "icon#9823" in item["fields"]:
            field(item, "icon#9823", "")
        if "description#9824" in item["fields"]:
            field(item, "description#9824", f"{split} logarithmic spectral bands")
        if "deprecated#10795" in item["fields"]:
            field(item, "deprecated#10795", False)
    field(value_type, "default_value#6958", 15)


def slider(x: int, width: int, model: dict, bindings: list[tuple[dict, dict]]) -> dict:
    target = obj(1685, "slider_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(x, PLOT_Y, width, PLOT_HEIGHT)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", "Spectral band gain: -infinity to +12 dB"),
        "help_id#10543": v("String", ""),
        "help_location#10546": v("Byte", 0),
        "data_model#6220": v("ObjectRef", 0),
        "is_horizontal#6244": v("Bool", False),
        "allow_jump#11134": v("Bool", True),
        "style#6263": v("Byte", 1),
        "color#7525": v("Int16", 999),
        "show_value_popup#10599": v("Bool", True),
        "show_value_popup_above#12358": v("Bool", True),
    })
    bindings.append((target["fields"]["data_model#6220"], model))
    return target


def label(text: str, x: int, y: int, width: int, color: int = 6, height: int = 4) -> dict:
    return obj(1683, "label_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(x, y, width, height)),
        "text#6219": v("String", text),
        "color#6520": v("Int16", color),
        "horizontal_alignment#6400": v("Byte", 1),
        "vertical_alignment#6401": v("Byte", 1),
    })


def trigger_panel_item(model: dict, bindings: list[tuple[dict, dict]]) -> dict:
    target = obj(1880, "trigger_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(5, 48, 24, 4)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", "Reset all 63 spectral gains to 0 dB"),
        "data_model#6220": v("ObjectRef", 0),
        "title#6241": v("String", "RESET"),
        "style#6694": v("Int32", 0),
    })
    bindings.append((target["fields"]["data_model#6220"], model))
    return target


def expression(text: str, target: dict, bindings: list[tuple[dict, dict]]) -> dict:
    result = obj(1728, "panel_expression", {
        "expression#6274": v("String", text),
        "panel_item#6275": v("ObjectRef", 0),
        "attribute_id#6316": v("Int32", 6309),
    })
    bindings.append((result["fields"]["panel_item#6275"], target))
    return result


def bar_shader(width: int, count: int, gain_indices: list[int], source_vectors: list[tuple[int, int]]) -> str:
    uniforms = ("audioLow", "audioMedium", "audioHigh")
    lanes = "xyzw"
    reads = []
    for local, gain_index in enumerate(gain_indices):
        vector = (gain_index // 8, 0 if gain_index % 8 < 4 else 1)
        uniform = uniforms[source_vectors.index(vector)]
        reads.append(f"    if (index == {local}) return {uniform}.{lanes[gain_index % 4]};")
    declarations = "\n".join(f"uniform float4 {name};" for name in uniforms[:len(source_vectors)])
    return f"""// Generated original SHARD bar segment.
{declarations}
float roundedBox(float2 p, float2 center, float2 size, float radius) {{
    float2 q = abs(p - center) - size + radius;
    return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - radius;
}}
float coverage(float distance, float pixel) {{ return 1. - smoothstep(-pixel * .6, pixel * .6, distance); }}
float readPacked(int index) {{
{chr(10).join(reads)}
    return 0.;
}}
half4 main(float2 fragCoord) {{
    float2 design = float2({width * 4}., {PLOT_HEIGHT * 4}.);
    float2 p = fragCoord / iResolution.xy * design;
    float pixel = max(design.x / iResolution.x, design.y / iResolution.y);
    float3 background = float3(.038, .050, .067);
    float3 rail = float3(.115, .145, .185);
    float3 boost = float3(.24, .78, .90);
    float3 cut = float3(.52, .42, .88);
    float3 col = background;
    float bandWidth = design.x / {float(count)};
    float zeroY = mix(design.y - 7., 7., 60. / 72.);
    for (int index = 0; index < {count}; ++index) {{
        float encodedValue = readPacked(index);
        float levelCode = floor(encodedValue * .5);
        float gainNormalized = encodedValue - levelCode * 2.;
        float gain = clamp(gainNormalized * 72. - 60., -60., 12.);
        float amplitude = clamp(levelCode / 255., 0., 1.);
        float gainY = mix(design.y - 7., 7., (gain + 60.) / 72.);
        float amplitudeY = mix(design.y - 4., 7., amplitude);
        float centerX = (float(index) + .5) * bandWidth;
        float body = coverage(roundedBox(p, float2(centerX, design.y * .5), float2(max(1., bandWidth * .5 - 1.), design.y * .5 - 3.), 1.2), pixel);
        col = mix(col, rail, body * .42);
        float meterVertical = step(amplitudeY, p.y) * step(p.y, design.y - 4.);
        float meterHorizontal = step(centerX - max(.7, bandWidth * .5 - 2.), p.x) * step(p.x, centerX + max(.7, bandWidth * .5 - 2.));
        col = mix(col, float3(.12, .42, .48), meterVertical * meterHorizontal * .72);
        float top = min(zeroY, gainY);
        float bottom = max(zeroY, gainY);
        float vertical = step(top, p.y) * step(p.y, bottom);
        float horizontal = step(centerX - max(.7, bandWidth * .5 - 2.), p.x) * step(p.x, centerX + max(.7, bandWidth * .5 - 2.));
        col = mix(col, gain >= 0. ? boost : cut, vertical * horizontal);
        float marker = (1. - smoothstep(pixel, pixel * 2., abs(p.y - gainY))) * horizontal;
        col = mix(col, float3(.78, .88, .92), marker);
    }}
    return half4(col, 1.);
}}
"""


def transform(shell: dict, binaries: dict[str, bytes]) -> tuple[dict, list[str]]:
    result = copy.deepcopy(shell)
    body = result["body"]
    original_objects = list(h.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(original_objects, 1)}
    input_atom = next(item for item in original_objects if item["class_id"] == 2000)
    compensation = next(item for item in original_objects if item["class_id"] == 1371)
    decimal_template = next(item for item in original_objects if item["class_id"] == 289)
    indexed_template = next(item for item in original_objects if item["class_id"] == 180)
    core_template = next(item for item in original_objects if item["class_id"] == 1721)
    drawing_template = next(item for item in original_objects if item["class_id"] == 5512)
    surface_template = next(item for item in original_objects if item["class_id"] == 5517)
    knob_template = next(item for item in original_objects if item["class_id"] == 1687)
    delay_template = next(item for item in original_objects if item["class_id"] == 1438)
    panel = next(item for item in original_objects if item["class_id"] == 1680)
    grid = next(item for item in original_objects if item["class_id"] == 1681)
    port_templates = []
    for item in original_objects:
        if item["class_id"] == 1721:
            for key in ("nitro_inputs#15756", "nitro_outputs#15757"):
                port_templates.extend(entry["Object"] for entry in item["fields"][key]["value"])

    typed_bindings: list[tuple[dict, dict]] = []
    list_bindings: list[tuple[dict, dict]] = []

    def bind(wrapper: dict, target: dict) -> None:
        wrapper.clear()
        wrapper.update(v("ObjectRef", 0))
        typed_bindings.append((wrapper, target))

    def connected(source: dict | None = None, port: int = 0) -> dict:
        item = lab.connection()
        if source is not None:
            bind(item["Object"]["fields"]["source_component#248"], source)
            item["Object"]["fields"]["outport_index#249"]["value"] = port
        return item

    if input_atom["class_id"] != 2000 or compensation["class_id"] != 1371:
        raise AssertionError("reviewed current audio shell changed")
    input_proxy = next(item for item in h.iter_owned_objects(input_atom) if item["class_id"] == 154)
    note_proxy = copy.deepcopy(body["fields"]["proxy_in_ports#177"]["value"][1]["Object"])
    compensation_connections = compensation["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    bind(compensation_connections[0]["Object"]["fields"]["source_component#248"], input_proxy)

    trigger_settings = copy.deepcopy(decimal_template["fields"]["settings#6194"]["value"])
    reset_trigger = obj(239, "trigger_atom", {
        "settings#6194": v("Object", trigger_settings),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "RESET"),
        "name#374": v("String", "Reset"),
        "short_name#821": v("String", "Reset"),
    })
    lab.connections(reset_trigger, [])
    reset_counter = copy.deepcopy(core_template)
    if configure_nitro(reset_counter, binaries["reset_counter"], port_templates) != "shard_reset_counter":
        raise AssertionError("reset-counter ABI changed")
    lab.connections(reset_counter, [connected(reset_trigger)])
    reset_bus = copy.deepcopy(core_template)
    if configure_nitro(reset_bus, binaries["reset"], port_templates) != "shard_reset":
        raise AssertionError("reset ABI changed")
    lab.connections(reset_bus, [connected(reset_counter)])

    gains = []
    for index in range(63):
        gain = copy.deepcopy(decimal_template)
        configure_decimal(gain, f"Gain {index + 1:02d}", f"GAIN{index + 1:02d}", -60., 12., 0., domain=1, unit=2, origin=2, step=.25)
        gain["class_id"] = 2037
        gain["class_name"] = "settable_decimal_value_atom"
        lab.connections(gain, [connected(reset_bus)])
        gains.append(gain)
    mix = copy.deepcopy(decimal_template)
    configure_decimal(mix, "Mix", "MIX", 0., 1., 1., domain=0, unit=1, origin=0, step=.005)
    split = copy.deepcopy(indexed_template)
    configure_split(split)

    pack_offsets = []
    for pack_index in range(8):
        offset = copy.deepcopy(core_template)
        if configure_nitro(offset, binaries[f"pack_offset_{pack_index}"], port_templates) != f"shard_pack_offset_{pack_index}":
            raise AssertionError(f"pack-offset {pack_index} ABI changed")
        lab.connections(offset, [connected(gains[pack_index * 8])])
        pack_offsets.append(offset)

    gain_packs = []
    for pack_index in range(8):
        component = copy.deepcopy(core_template)
        if configure_nitro(component, binaries["gain_pack"], port_templates) != "shard_gain_pack":
            raise AssertionError("gain pack ABI changed")
        pack_connections = [connected(compensation)]
        pack_connections.extend(
            connected(gains[min(pack_index * 8 + lane, 62)]) if pack_index * 8 + lane < 63 else connected()
            for lane in range(8)
        )
        pack_connections.extend((connected(split), connected(pack_offsets[pack_index])))
        lab.connections(component, pack_connections)
        gain_packs.append(component)

    state = copy.deepcopy(core_template)
    if configure_nitro(state, binaries["panel_state"], port_templates) != "shard_panel_state":
        raise AssertionError("panel state ABI changed")
    lab.connections(state, [connected(mix), connected(split)])

    core = copy.deepcopy(core_template)
    if configure_nitro(core, binaries["shard"], port_templates) != "shard":
        raise AssertionError("SHARD ABI changed")
    core_connections = [connected(compensation)]
    for pack in gain_packs:
        core_connections.extend((connected(pack, 0), connected(pack, 1)))
    core_connections.extend((connected(mix), connected(split)))
    lab.connections(core, core_connections)

    delay = copy.deepcopy(delay_template)
    delay["class_id"] = 1437
    delay["class_name"] = "processing_delay_placeholder_component"
    delay["fields"] = {
        "settings#6194": delay["fields"]["settings#6194"],
        "delay_in_samples#5331": v("Int16", 2048),
        "placeholder_delay_unit#5333": v("Byte", 1),
        "include_input_latency#6435": v("Bool", False),
        "include_output_latency#5334": v("Bool", False),
        "include_block_size#7158": v("Bool", False),
    }
    lab.connections(delay, [connected(core), connected()])

    drawings = []
    surfaces = []
    shaders = []
    control = copy.deepcopy(drawing_template)
    control_shader = (HERE / "control.sksl").read_text(encoding="utf-8")
    field(control, "#16316", control_shader)
    field(control, "preset_identifier#701", "SHARD_CONTROLS_DRAWING")
    field(control, "prevent_parent_from_sleeping#11002", False)
    lab.connections(control, [connected(state)] + [connected() for _ in range(8)])
    drawings.append(control)
    control_surface = copy.deepcopy(surface_template)
    bind(control_surface["fields"]["data_model#6220"], control)
    lab.layout(control_surface, 0, 0, WIDTH, HEIGHT)
    surfaces.append(control_surface)
    shaders.append(control_shader)

    bar_surfaces_by_split: dict[int, list[dict]] = {}
    offset = 0
    for split_count in SPLITS:
        mode_surfaces = []
        band_offset = 0
        for segment_index, count in enumerate(SEGMENT_SIZES[split_count]):
            x0 = PLOT_X + (band_offset * PLOT_WIDTH) // split_count
            x1 = PLOT_X + ((band_offset + count) * PLOT_WIDTH) // split_count
            gain_indices = list(range(band_offset, band_offset + count))
            drawing = copy.deepcopy(drawing_template)
            field(drawing, "preset_identifier#701", f"SHARD_BARS_{split_count}_{segment_index}")
            field(drawing, "prevent_parent_from_sleeping#11002", False)
            used_outputs = []
            for gain_index in gain_indices:
                key = (gain_index // 8, 0 if gain_index % 8 < 4 else 1)
                if key not in used_outputs:
                    used_outputs.append(key)
            if len(used_outputs) > 3:
                raise AssertionError("bar segment exceeds the three-vector drawing ABI")
            lab.connections(drawing, [connected(gain_packs[pack], output) for pack, output in used_outputs]
                            + [connected() for _ in range(9 - len(used_outputs))])
            shader = bar_shader(x1 - x0, count, gain_indices, used_outputs)
            field(drawing, "#16316", shader)
            surface = copy.deepcopy(surface_template)
            bind(surface["fields"]["data_model#6220"], drawing)
            lab.layout(surface, x0, PLOT_Y, x1 - x0, PLOT_HEIGHT)
            drawings.append(drawing)
            surfaces.append(surface)
            shaders.append(shader)
            mode_surfaces.append(surface)
            band_offset += count
        if band_offset != split_count:
            raise AssertionError((split_count, band_offset))
        bar_surfaces_by_split[split_count] = mode_surfaces
        offset += len(mode_surfaces)

    knobs = []
    for model, rectangle, tooltip in (
        (split, (7, 12, 20, 12), "Number of logarithmic spectral bands: 3, 7, 15, 31, or 63"),
        (mix, (7, 31, 20, 10), "Latency-aligned spectral dry/wet mix"),
    ):
        knob = copy.deepcopy(knob_template)
        bind(knob["fields"]["data_model#6220"], model)
        lab.layout(knob, *rectangle)
        field(knob, "title#6241", "")
        field(knob, "tooltip_text#6867", tooltip)
        field(knob, "show_value_popup#10569", True)
        knobs.append(knob)

    reset_item = trigger_panel_item(reset_trigger, typed_bindings)

    slider_items = []
    expressions = []
    for split_count in SPLITS:
        for index in range(split_count):
            x0 = PLOT_X + (index * PLOT_WIDTH) // split_count
            x1 = PLOT_X + ((index + 1) * PLOT_WIDTH) // split_count
            item = slider(x0, max(1, x1 - x0), gains[index], typed_bindings)
            slider_items.append(item)
            expressions.append(expression(f"SPLIT=={split_count}", item, typed_bindings))
        for surface in bar_surfaces_by_split[split_count]:
            expressions.append(expression(f"SPLIT=={split_count}", surface, typed_bindings))

    foreground = [
        label("SPLIT", 5, 26, 24),
        label("MIX", 5, 42, 24),
        label("+12", 34, 4, 8),
        label("0", 34, 11, 8),
        label("-INF", 34, 45, 8),
    ]
    field(grid, "layout_settings#6226", None, "NullObject")
    field(grid, "items#6221", [{"Object": item} for item in knobs + slider_items + surfaces + [reset_item] + foreground])
    field(grid, "brightness#6245", 0)
    field(panel, "width#6232", WIDTH)
    field(panel, "height#6233", HEIGHT)
    field(panel, "name#6211", "Main")
    field(panel, "root_item#6212", grid, "Object")
    field(panel, "expressions#6277", [{"Object": item} for item in expressions])
    body["fields"]["panels#6213"] = v("ObjectList", [{"Object": panel}])
    body["fields"]["inspector_panel#9820"] = v("NullObject")
    body["fields"]["prevent_sleep#14608"] = v("Bool", False)

    body["fields"]["child_components#173"] = v("ObjectList", [
        {"Object": item} for item in (
            input_atom, compensation, reset_trigger, reset_counter, reset_bus, *gains, mix, split,
            *pack_offsets, *gain_packs, state, core, delay, *drawings
        )
    ])
    proxy_entry = {"ObjectRef": 0}
    list_bindings.append((proxy_entry, input_proxy))
    body["fields"]["proxy_in_ports#177"] = v("ObjectList", [proxy_entry, {"Object": note_proxy}])
    output_proxy = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    lab.connections(output_proxy, [connected(delay)])

    metadata = result["metadata"]["fields"]
    for key in ("device_name", "preset_name"):
        metadata[key] = v("String", NAME)
    for key in ("device_id", "device_uuid"):
        metadata[key]["value"] = UUID
    for key in ("creator", "device_creator"):
        metadata[key]["value"] = "Polarity"
    metadata["device_description"]["value"] = "Variable-resolution logarithmic spectral gain shaper."
    metadata["tags"]["value"] = "spectral equalizer fft gain shaper"
    for key, value in (
        ("device_UUID#385", UUID), ("device_name#386", NAME), ("creator#387", "Polarity"),
        ("description#2057", metadata["device_description"]["value"]),
        ("keywords#389", "spectral equalizer fft gain shaper"), ("category#390", "Spectral"),
    ):
        field(body, key, value)

    objects = list(h.iter_owned_objects(body))
    identities = {id(item): index for index, item in enumerate(objects, 1)}
    remap = {old_id: identities[id(item)] for old_id, item in enumerate(original_objects, 1) if id(item) in identities}
    for item in objects:
        h.update_direct_refs(item, lambda reference: remap.get(reference, reference))
    for wrapper, target in typed_bindings:
        wrapper["value"] = identities[id(target)]
    for wrapper, target in list_bindings:
        wrapper["ObjectRef"] = identities[id(target)]
    return result, shaders


def validate(document: dict, binaries: dict[str, bytes], shaders: list[str]) -> dict:
    objects = list(h.iter_owned_objects(document["body"]))
    for index, item in enumerate(objects, 1):
        for reference in h.direct_refs(item):
            if not 1 <= reference <= len(objects):
                raise AssertionError((index, reference))
            if item["class_id"] == 105 and reference >= index:
                raise AssertionError((index, reference))
    text = json.dumps(document)
    for forbidden in ("Caviio", "GLUE_", "glue comp", "48f19fd1-d95f-57d0-9cd1-2fcc742d21ca", "glyph37"):
        if forbidden in text:
            raise AssertionError(f"donor marker survived: {forbidden}")
    cores = [item for item in objects if item["class_id"] == 1721]
    embedded = [bytes(item["fields"]["code_storage#10421"]["value"])[1:] for item in cores]
    if (embedded.count(binaries["shard"]) != 1
            or embedded.count(binaries["gain_pack"]) != 8
            or any(embedded.count(binaries[f"pack_offset_{index}"]) != 1 for index in range(8))
            or embedded.count(binaries["panel_state"]) != 1
            or embedded.count(binaries["reset_counter"]) != 1
            or embedded.count(binaries["reset"]) != 1):
        raise AssertionError("embedded Nitro component counts changed")
    controls = [
        item for item in objects
        if item["class_id"] in (180, 289, 2037)
        and item["fields"].get("preset_identifier#701", {}).get("value")
    ]
    presets = {item["fields"]["preset_identifier#701"]["value"] for item in controls}
    if presets != {"MIX", "SPLIT", *{f"GAIN{index:02d}" for index in range(1, 64)}}:
        raise AssertionError("persistent parameter set changed")
    if sum(item["class_id"] == 239 for item in objects) != 1 or sum(item["class_id"] == 1880 for item in objects) != 1:
        raise AssertionError("reset trigger contract changed")
    if sum(item["class_id"] == 2037 for item in objects) != 63:
        raise AssertionError("resettable gain contract changed")
    if sum(item["class_id"] == 1685 for item in objects) != sum(SPLITS):
        raise AssertionError("mode slider count changed")
    if sum(item["class_id"] == 5512 for item in objects) != 14 or sum(item["class_id"] == 5517 for item in objects) != 14:
        raise AssertionError("drawing partition changed")
    if sum(item["class_id"] == 1437 for item in objects) != 1:
        raise AssertionError("fixed latency placeholder missing")
    if {item["fields"]["#16316"]["value"] for item in objects if item["class_id"] == 5512} != set(shaders):
        raise AssertionError("embedded shader set changed")
    panel = next(item for item in objects if item["class_id"] == 1680)
    if [panel["fields"][key]["value"] for key in ("width#6232", "height#6233")] != [WIDTH, HEIGHT]:
        raise AssertionError("panel extent changed")
    return {
        "name": NAME,
        "uuid": UUID,
        "nitro_components": {"shard": 1, "shard_gain_pack": 8, "shard_pack_offset": 8, "shard_panel_state": 1, "shard_reset_counter": 1, "shard_reset": 1},
        "persistent_parameters": 65,
        "gain_parameters": 63,
        "reset_triggers": 1,
        "analyzer_bands": 63,
        "split_modes": list(SPLITS),
        "native_sliders": sum(SPLITS),
        "drawing_surfaces": 14,
        "latency_samples": 2048,
        "panel_grid": [WIDTH, HEIGHT],
        "status": "offline-verified",
    }


def build_candidate(output: Path, *, compiler_inputs: Path) -> dict:
    compiler = load(ROOT / "scripts/compiler_profiles.py", "shard_compiler_profiles")
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    parser, _ = compiler.document_parser(inputs, profile)
    output.mkdir(parents=True, exist_ok=True)
    shell = source_shell.audio_effect()
    binaries = {}
    compiler_evidence = []
    for name in ("gain_pack", *(f"pack_offset_{index}" for index in range(8)), "panel_state", "reset_counter", "reset", "shard"):
        path = output / f"{name}.nitrobin"
        compiler_evidence.append(compiler.compile_source(HERE / f"{name}.nitro", path, compiler_inputs))
        binary = path.read_bytes()
        if lab.serialize_nitrobin(lab.decompile_nitrobin(binary)) != binary:
            raise AssertionError(f"{name} Nitro AST roundtrip changed")
        binaries[name] = binary
    candidate, shaders = transform(shell, binaries)
    if candidate != transform(shell, binaries)[0]:
        raise AssertionError("SHARD transform is not deterministic")
    report = validate(candidate, binaries, shaders)
    json_path = output / "shard-hybrid.json"
    json_path.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
    artifact = output / f"{NAME}.bwdevice"
    h.run([str(parser), "from-json", str(json_path), str(artifact)])
    h.run([str(parser), "roundtrip", str(artifact)])
    recovered = json.loads(h.run([str(parser), "to-json", str(artifact)]).stdout)
    validate(recovered, binaries, shaders)
    report.update({
        "sha256": h.digest_file(artifact),
        "target": f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
        "compiler_evidence": compiler_evidence,
        "host_verification": "not-live-tested",
    })
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    arguments = parser.parse_args()
    if arguments.out:
        print(json.dumps(build_candidate(arguments.out, compiler_inputs=arguments.compiler_inputs), indent=2))
        return 0
    from devices.common.standard_output import build_to_manifest
    print(json.dumps(build_to_manifest(HERE, build_candidate, arguments.compiler_inputs), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
