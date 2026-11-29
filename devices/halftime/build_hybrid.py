"""Build Halftime's original graph and custom Bitwig panel from local source."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path
import re
import sys
from devices.halftime import current_format, original_seed
from devices.normalizer import current_format as document_format


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(path: Path, name: str):
    """Load one repository module without requiring package marker files."""
    sys.path.insert(0, str(path.parent))
    try:
        specification = importlib.util.spec_from_file_location(name, path)
        if specification is None or specification.loader is None:
            raise RuntimeError(f"cannot load module: {path}")
        module = importlib.util.module_from_spec(specification)
        sys.modules[name] = module
        specification.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(path.parent))


legacy = load(HERE / "build.py", "halftime_hybrid_legacy")
from devices.common import panel_helpers as lab  # noqa: E402
h = lab.helpers
v, obj, field = lab.value, lab.obj, lab.field

WIDTH = 112
HEIGHT = 53
INTEGER_CLASS = 394
INTEGER_VALUE_TYPE_CLASS = 143

# Native hit rectangles and shader geometry share this single definition.
DIALS = {
    "Pitch": (5, 31, 18, 14, 24.0),
    "Bars": (35, 32, 14, 13, 20.0),
    "Mix": (63, 32, 14, 13, 20.0),
    "Fade": (91, 32, 14, 13, 20.0),
}


def set_existing(target: dict, key: str, data, kind: str) -> None:
    """Set an observed field or add it with its pinned current wire type."""
    if key in target["fields"]:
        target["fields"][key]["value"] = data
    else:
        target["fields"][key] = v(kind, data)


def shader_source() -> str:
    """Return the original shader with geometry generated from native hits."""
    definitions = [f"const float2 DESIGN_SIZE = float2({WIDTH * 4}., {HEIGHT * 4}.);"]
    for name, (x, y, width, height, radius) in DIALS.items():
        definitions.extend(
            (
                f"const float2 {name.upper()}_CENTER = float2({(x + width / 2) * 4}, {(y + height / 2) * 4});",
                f"const float {name.upper()}_RADIUS = {radius};",
            )
        )
    return "\n".join(definitions) + "\n" + (HERE / "panel.sksl").read_text(encoding="utf-8")


def original_graph(source: str):
    """Build the Halftime graph without a template document."""
    return original_seed.graph(source)


def project_graph(document, shell: dict, binary: bytes) -> tuple[dict, dict[int, dict]]:
    """Project the exact legacy graph into the hash-pinned current shell."""
    known = document_format.field_types()

    converted: dict[int, dict] = {}
    omitted = {6264, 1943, 6384, 179, 297, 298, 823}

    def convert_value(value, field_id: int):
        if value is None:
            return v("NullObject")
        if isinstance(value, dict):
            if "object_ref" in value:
                return v("ObjectRef", value["object_ref"])
            if value.get("type") == "color":
                rgba = value["data"]
                return v("Color", rgba + [1.0] if len(rgba) == 3 else rgba)
            return v("Object", convert(value))
        if isinstance(value, list):
            return v(
                "ObjectList",
                [
                    {"ObjectRef": item["object_ref"]}
                    if "object_ref" in item
                    else {"Object": convert(item)}
                    for item in value
                ],
            )
        if isinstance(value, bool):
            return v("Bool", value)
        if field_id in known:
            kind = known[field_id][1]
            if kind == "Byte" and isinstance(value, int) and not 0 <= value <= 255:
                kind = "Int32"
            return v(kind, value)
        if isinstance(value, str):
            return v("String", value)
        if isinstance(value, float):
            return v("Double", value)
        return v("Int32", value)

    def convert(source: dict) -> dict:
        match = re.fullmatch(r"(?:\w+\.)?(\w+)\((\d+)\)", source["class"])
        if match is None:
            raise AssertionError(f"unsupported legacy class spelling: {source['class']}")
        name, class_id = match.group(1), int(match.group(2))
        target = obj(class_id, name, {})
        converted[source["object_id"]] = target
        for key, value in source["data"].items():
            field_id = int(key.split("(")[-1][:-1])
            if field_id in omitted:
                continue
            current_key = known.get(field_id, (key.split("(")[0] + "#" + str(field_id), ""))[0]
            target["fields"][current_key] = convert_value(value, field_id)
        if class_id == 1721:
            target["fields"].update(
                {
                    "code_storage#10421": v("ByteArray", list(b"\0" + binary)),
                    "is_code_storage_binary_ast#14616": v("Bool", True),
                    "use_code_path#11360": v("Bool", False),
                    "code_path#11357": v("String", ""),
                }
            )
        return target

    result = copy.deepcopy(shell)
    body = convert(document.contents)
    result["body"] = body
    for key, value in shell["body"]["fields"].items():
        if key not in body["fields"]:
            body["fields"][key] = copy.deepcopy(value)
    for key in (
        "inspector_panel#9820",
        "context_menu_panel#6834",
        "header_area_panel#6417",
        "maximized_panel#7549",
        "synth_display_panel#10713",
        "synth_overview_panel#10727",
        "mixer_eq_panel#10992",
    ):
        body["fields"][key] = v("NullObject")
    body["fields"]["prevent_sleep#14608"] = v("Bool", False)
    body["fields"]["keywords#389"] = v("String", "halftime tape buffer pitch time")

    metadata = result["metadata"]["fields"]
    for key, value in document.metadata["data"].items():
        if key in metadata:
            metadata[key]["value"] = value
    metadata["has_audio_input"]["value"] = True
    metadata["has_audio_output"]["value"] = True
    metadata["preset_name"]["value"] = legacy.DEVICE_NAME
    metadata["device_creator"]["value"] = "Polarity"
    metadata["tags"]["value"] = "halftime tape buffer pitch time"
    return result, converted


def configure_integer_bars(target: dict) -> None:
    """Replace the decimal Bars parameter with a true five-step integer atom."""
    template = current_format.integer_bars(target["fields"]["settings#6194"])
    target.clear()
    target.update(template)
    for key, text in (
        ("preset_identifier#701", "BARS"),
        ("name#374", "Bars"),
        ("short_name#821", "Bars"),
        ("modulations_to_ignore#3826", ""),
    ):
        field(target, key, text)
    field(target, "value#828", 1)
    field(target, "allow_automation#7489", True)
    field(target, "allow_modulation#7490", True)
    value_type = target["fields"]["value_type#702"]["value"]
    if value_type["class_id"] != INTEGER_VALUE_TYPE_CLASS:
        raise AssertionError("reviewed integer parameter template changed")
    for key, value in (
        ("min#345", 1),
        ("max#346", 5),
        ("default_value#6956", 1),
        ("pixel_step_size#4724", 0.08),
        ("is_periodic#16666", False),
    ):
        field(value_type, key, value)


def compiled_ports(binary: bytes) -> tuple[str, dict[bool, list[dict]]]:
    """Read the compiled AST declarations used by the persisted-port checks."""
    ast = lab.decompile_nitrobin(binary)
    component = ast.children[0][0]
    if component.kind != "ComponentDeclaration":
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
        ports[is_input].append(
            {
                "name#8557": name,
                "channel_count#8559": channels,
                "index#8560": len(ports[is_input]),
                "kind#8561": kind,
                "is_input#8562": is_input,
                "is_double_precision#10071": kind == 1 and scalar == "Float64Type",
                "event_size#8565": 4 if event_type == "f32" else 0,
                "event_type#8566": event_type,
            }
        )
    return component.children[0], ports


def configure_compiled_nitro(component: dict, binary: bytes) -> str:
    """Replace a copied Nitro atom with one exact compiled component ABI."""
    name, ports = compiled_ports(binary)
    field(component, "code_storage#10421", list(b"\0" + binary))
    field(component, "is_code_storage_binary_ast#14616", True)
    field(component, "use_code_path#11360", False)
    field(component, "code_path#11357", "")
    for is_input, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
        templates = component["fields"][key]["value"]
        if not templates:
            raise AssertionError(f"reviewed Nitro atom has no {key} template")
        entries = []
        for specification in ports[is_input]:
            matching = [
                entry["Object"]
                for entry in templates
                if entry["Object"]["fields"]["kind#8561"]["value"]
                == specification["kind#8561"]
            ]
            if specification["kind#8561"] == 1:
                matching = [
                    port
                    for port in matching
                    if port["fields"]["channel_count#8559"]["value"]
                    == specification["channel_count#8559"]
                ] or matching
            if not matching:
                raise AssertionError(
                    f"reviewed Nitro atom has no compatible {key} template"
                )
            port_template = matching[0]
            port = copy.deepcopy(port_template)
            for field_name, expected_value in specification.items():
                field(port, field_name, expected_value)
            entries.append({"Object": port})
        field(component, key, entries)
    return name


def transform(
    document, shell: dict, binary: bytes, panel_binary: bytes, shader: str
) -> dict:
    """Add the custom panel, current I/O shell, and integer Bars control."""
    result, converted = project_graph(document, shell, binary)
    body = result["body"]
    models = {
        item["data"].get("name(374)"): item["object_id"]
        for item in legacy.walk_objects(document.contents)
        if "name(374)" in item["data"]
    }
    if set(models) != {"Pitch", "Bars", "Fade", "Mix"}:
        raise AssertionError(f"unexpected Halftime controls: {sorted(models)}")
    configure_integer_bars(converted[models["Bars"]])

    input_atom = current_format.audio_source()
    compensation = current_format.delay_compensation()
    input_proxy = next(item for item in h.iter_owned_objects(input_atom) if item["class_id"] == 154)
    note_proxy = current_format.proxy(note=True)
    core = next(item for item in h.iter_owned_objects(body) if item["class_id"] == 1721)

    typed_bindings: list[tuple[dict, dict]] = []
    list_bindings: list[tuple[dict, dict]] = []

    def bind_typed(wrapper: dict, target: dict) -> None:
        wrapper.clear()
        wrapper.update(v("ObjectRef", 0))
        typed_bindings.append((wrapper, target))

    compensation_connection = compensation["fields"]["settings#6194"]["value"]["fields"][
        "inport_connections#614"
    ]["value"][0]["Object"]["fields"]["source_component#248"]
    # The delay-compensation input is wired to the audio source's embedded
    # proxy port in the reviewed shell. Pointing it at the outer source atom is
    # accepted by the offline document parser, but Bitwig removes that invalid
    # connection and then crashes while converting the device.
    bind_typed(compensation_connection, input_proxy)
    core_connections = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    bind_typed(core_connections[0]["Object"]["fields"]["source_component#248"], compensation)

    # Keep the 16 MB, stateful audio processor at its historically proven
    # single-output ABI. A separate tiny component owns the two drawing
    # vectors, matching Normalizer's live-tested architecture and avoiding a
    # mixed audio/display output table on the large JIT wrapper.
    state = copy.deepcopy(core)
    if configure_compiled_nitro(state, panel_binary) != "halftime_panel_state":
        raise AssertionError("compiled Halftime panel-state component changed")
    transport = next(
        item for item in converted.values() if item["class_id"] == 1839
    )
    state_connections = [lab.connection() for _ in range(6)]
    for connection, target, port in zip(
        state_connections,
        (
            converted[models["Pitch"]],
            converted[models["Bars"]],
            converted[models["Fade"]],
            converted[models["Mix"]],
            transport,
            transport,
        ),
        (0, 0, 0, 0, 1, 0),
    ):
        source = connection["Object"]["fields"]["source_component#248"]
        bind_typed(source, target)
        connection["Object"]["fields"]["outport_index#249"]["value"] = port
    lab.connections(state, state_connections)

    current_objects = list(h.iter_owned_objects(body))
    panel = next(item for item in current_objects if item["class_id"] == 1680)
    grid = panel["fields"]["root_item#6212"]["value"]
    inherited_items = [entry["Object"] for entry in grid["fields"]["items#6221"]["value"]]
    knobs = [item for item in inherited_items if item["class_id"] == 1687]
    if len(knobs) != 4:
        raise AssertionError("reviewed Halftime panel must contain four native knobs")
    for knob in knobs:
        model_id = knob["fields"]["data_model#6220"]["value"]
        name = next(candidate for candidate, object_id in models.items() if object_id == model_id)
        x, y, width, height, _ = DIALS[name]
        lab.layout(knob, x, y, width, height)
        set_existing(knob, "title#6241", "", "String")
        set_existing(knob, "show_value_popup#10569", True, "Bool")
        if name != "Bars":
            set_existing(knob, "attribute_id#11012", 255, "Int16")
        set_existing(knob, "tooltip_text#6867", {
            "Pitch": "Tape speed: -24 to +24 ST",
            "Bars": "Capture length: 1 to 5 whole bars",
            "Mix": "Equal-power dry/wet mix",
            "Fade": "Rolling-buffer transition time",
        }[name], "String")

    drawing = document_format.drawing_atom(shader)
    surface = document_format.surface_item(0, lab.grid_layout(0, 0, WIDTH, HEIGHT))
    field(drawing, "#16316", shader)
    field(drawing, "preset_identifier#701", "HALFTIME_DRAWING")
    field(drawing, "prevent_parent_from_sleeping#11002", False)
    drawing_connections = [lab.connection() for _ in range(9)]
    for port in (0, 1):
        source = drawing_connections[port]["Object"]["fields"]["source_component#248"]
        bind_typed(source, state)
        drawing_connections[port]["Object"]["fields"]["outport_index#249"]["value"] = port
    lab.connections(drawing, drawing_connections)
    bind_typed(surface["fields"]["data_model#6220"], drawing)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)

    def label(text: str, x: int, y: int, width: int, color: int = 6) -> dict:
        return obj(
            1683,
            "label_panel_item",
            {
                "layout_settings#6226": v("Object", lab.grid_layout(x, y, width, 4)),
                "text#6219": v("String", text),
                "color#6520": v("Int16", color),
                "horizontal_alignment#6400": v("Byte", 1),
                "vertical_alignment#6401": v("Byte", 1),
            },
        )

    foreground = [
        label("0", 11, 27, 6),
        label("-12", 0, 32, 5),
        label("-24", 0, 40, 5),
        label("+12", 23, 32, 5),
        label("+24", 23, 40, 5),
        label("3", 39, 28, 6),
        label("2", 30, 33, 5),
        label("1", 30, 41, 5),
        label("4", 49, 33, 5),
        label("5", 49, 41, 5),
        label("PITCH", 3, 48, 22),
        label("BARS", 31, 48, 22),
        label("MIX", 59, 48, 22),
        label("FADE", 87, 48, 22),
    ]
    field(grid, "layout_settings#6226", None, "NullObject")
    field(grid, "items#6221", [{"Object": item} for item in knobs + [surface] + foreground])
    field(grid, "brightness#6245", 0)
    field(panel, "width#6232", WIDTH)
    field(panel, "height#6233", HEIGHT)
    field(panel, "name#6211", "Main")
    field(panel, "expressions#6277", [], "ObjectList")
    body["fields"]["panels#6213"] = v("ObjectList", [{"Object": panel}])
    body["fields"]["prevent_sleep#14608"] = v("Bool", False)

    old_children = body["fields"]["child_components#173"]["value"]
    if not old_children or old_children[0].get("Object") is not core:
        raise AssertionError("projected Halftime core ownership changed")
    body["fields"]["child_components#173"]["value"] = [
        {"Object": input_atom},
        {"Object": compensation},
        {"Object": core},
        *old_children[1:],
        {"Object": state},
        {"Object": drawing},
    ]
    proxy_entry = {"ObjectRef": 0}
    list_bindings.append((proxy_entry, input_proxy))
    body["fields"]["proxy_in_ports#177"] = v(
        "ObjectList", [proxy_entry, {"Object": note_proxy}]
    )

    metadata = result["metadata"]["fields"]
    metadata["preset_name"]["value"] = legacy.DEVICE_NAME
    metadata["device_creator"]["value"] = "Polarity"
    metadata["tags"]["value"] = "halftime tape buffer pitch time"
    for key, value in (
        ("device_UUID#385", legacy.DEVICE_UUID),
        ("device_name#386", legacy.DEVICE_NAME),
        ("creator#387", "Polarity"),
        ("description#2057", legacy.DEVICE_DESCRIPTION),
        ("keywords#389", "halftime tape buffer pitch time"),
        ("category#390", "Audio FX"),
    ):
        body["fields"][key] = v("String", value)

    objects = list(h.iter_owned_objects(body))
    identities = {id(item): index for index, item in enumerate(objects, 1)}
    remap = {
        old_id: identities[id(item)]
        for old_id, item in converted.items()
        if id(item) in identities
    }
    for item in objects:
        h.update_direct_refs(item, lambda reference: remap.get(reference, reference))
    for wrapper, target in typed_bindings:
        wrapper["value"] = identities[id(target)]
    for wrapper, target in list_bindings:
        wrapper["ObjectRef"] = identities[id(target)]
    return result


def validate(
    document: dict, binary: bytes, panel_binary: bytes, shader: str
) -> dict:
    """Enforce graph, port, control, panel, and drawing postconditions."""
    objects = list(h.iter_owned_objects(document["body"]))
    for index, item in enumerate(objects, 1):
        for reference in h.direct_refs(item):
            if not 1 <= reference <= len(objects):
                raise AssertionError((index, reference))
        if item["class_id"] == 105:
            source = item["fields"]["source_component#248"]
            if source["type"] == "ObjectRef" and source["value"] >= index:
                raise AssertionError((index, source))

    text = json.dumps(document)
    for forbidden in (
        "Caviio",
        "GLUE_",
        "glue comp",
        "glyph37",
        "48f19fd1-d95f-57d0-9cd1-2fcc742d21ca",
    ):
        if forbidden in text:
            raise AssertionError(f"donor marker survived: {forbidden}")
    if document["metadata"]["fields"]["device_uuid"]["value"] != legacy.DEVICE_UUID:
        raise AssertionError("Halftime identity changed")

    cores = [item for item in objects if item["class_id"] == 1721]
    if len(cores) != 2:
        raise AssertionError("Halftime must contain audio and panel-state Nitro components")
    by_binary = {
        bytes(item["fields"]["code_storage#10421"]["value"])[1:]: item
        for item in cores
    }
    if set(by_binary) != {binary, panel_binary}:
        raise AssertionError("embedded Nitro binaries changed")
    core = by_binary[binary]
    state = by_binary[panel_binary]

    def validate_ports(component: dict, expected_binary: bytes, expected_name: str,
                       expected_inputs: int, expected_outputs: int) -> None:
        if lab.serialize_nitrobin(lab.decompile_nitrobin(expected_binary)) != expected_binary:
            raise AssertionError(f"{expected_name} Nitro AST roundtrip changed")
        name, ports = compiled_ports(expected_binary)
        if name != expected_name or len(ports[True]) != expected_inputs or len(ports[False]) != expected_outputs:
            raise AssertionError(f"compiled {expected_name} ABI changed")
        for is_input, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
            stored = component["fields"][key]["value"]
            if len(stored) != len(ports[is_input]):
                raise AssertionError((key, len(stored), len(ports[is_input])))
            for entry, expected in zip(stored, ports[is_input]):
                for field_name, expected_value in expected.items():
                    if entry["Object"]["fields"][field_name]["value"] != expected_value:
                        raise AssertionError((name, field_name, expected_value))

    validate_ports(core, binary, "halftime", 9, 1)
    validate_ports(state, panel_binary, "halftime_panel_state", 6, 2)
    core_connections = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    if len(core_connections) != 9:
        raise AssertionError("Halftime must keep nine graph inputs")

    def resolve(wrapper: dict) -> dict:
        if wrapper["type"] == "Object":
            return wrapper["value"]
        if wrapper["type"] == "ObjectRef":
            return objects[wrapper["value"] - 1]
        raise AssertionError(wrapper)

    transport = next(item for item in objects if item["class_id"] == 1839)
    if not transport["fields"]["use_double_precision_beattime#10070"]["value"]:
        raise AssertionError("Halftime requires double-precision Beat Time")

    def validate_transport(connections, outputs) -> None:
        for entry, port in zip(connections, outputs, strict=True):
            fields = entry["Object"]["fields"]
            if (resolve(fields["source_component#248"]) is not transport
                    or fields["outport_index#249"]["value"] != port):
                raise AssertionError("Halftime transport connections changed")

    validate_transport(core_connections[5:], legacy.TRANSPORT_GRAPH_OUTPUTS)

    audio_source = resolve(core_connections[0]["Object"]["fields"]["source_component#248"])
    if audio_source["class_id"] != 1371:
        raise AssertionError("current shell compensation must feed Halftime audio")
    compensation_connections = audio_source["fields"]["settings#6194"]["value"]["fields"][
        "inport_connections#614"
    ]["value"]
    if len(compensation_connections) != 1:
        raise AssertionError("delay compensation must have exactly one audio input")
    compensation_source = resolve(
        compensation_connections[0]["Object"]["fields"]["source_component#248"]
    )
    if compensation_source["class_id"] != 154:
        raise AssertionError("delay compensation must use the embedded audio proxy")
    proxy_entries = document["body"]["fields"]["proxy_in_ports#177"]["value"]
    if (
        len(proxy_entries) != 2
        or "ObjectRef" not in proxy_entries[0]
        or objects[proxy_entries[0]["ObjectRef"] - 1] is not compensation_source
    ):
        raise AssertionError("device input must retain the reviewed audio/note proxy pair")
    note_proxy = proxy_entries[1].get("Object")
    note_port = None if note_proxy is None else note_proxy["fields"].get("port#301", {}).get("value")
    if (
        note_proxy is None
        or note_proxy["class_id"] != 154
        or note_port is None
        or note_port["class_id"] != 61
    ):
        raise AssertionError("second device input must remain the shell note proxy")

    state_connections = state["fields"]["settings#6194"]["value"]["fields"][
        "inport_connections#614"
    ]["value"]
    if len(state_connections) != 6:
        raise AssertionError("Halftime panel state must keep six graph inputs")
    state_sources = [
        resolve(entry["Object"]["fields"]["source_component#248"])
        for entry in state_connections
    ]
    if [
        item.get("fields", {}).get("name#374", {}).get("value")
        for item in state_sources[:4]
    ] != ["Pitch", "Bars", "Fade", "Mix"]:
        raise AssertionError("panel state controls are wired in the wrong order")
    validate_transport(state_connections[4:], (1, 0))

    controls = {
        item["fields"]["name#374"]["value"]: item
        for item in objects
        if item["class_id"] in (289, INTEGER_CLASS) and "name#374" in item["fields"]
    }
    if set(controls) != {"Pitch", "Bars", "Fade", "Mix"}:
        raise AssertionError(f"unexpected controls: {sorted(controls)}")
    pitch = controls["Pitch"]
    pitch_type = pitch["fields"]["value_type#702"]["value"]["fields"]
    if (
        pitch["fields"]["value#712"]["value"] != 0.0
        or pitch_type["min#292"]["value"] != -24.0
        or pitch_type["max#293"]["value"] != 24.0
        or pitch_type["default_value#891"]["value"] != 0.0
        or pitch_type["value_origin#3014"]["value"] != legacy.VALUE_ORIGIN_CENTER
    ):
        raise AssertionError("Pitch must be centered at 0 ST over -24..+24")
    bars = controls["Bars"]
    bars_type = bars["fields"]["value_type#702"]["value"]["fields"]
    if bars["class_id"] != INTEGER_CLASS or bars["fields"]["value#828"]["value"] != 1:
        raise AssertionError("Bars must be a persistent integer parameter")
    if [bars_type[key]["value"] for key in ("min#345", "max#346", "default_value#6956")] != [1, 5, 1]:
        raise AssertionError("Bars integer range changed")

    drawings = [item for item in objects if item["class_id"] == 5512]
    surfaces = [item for item in objects if item["class_id"] == 5517]
    if len(drawings) != 1 or len(surfaces) != 1:
        raise AssertionError("Halftime must contain one drawing and one surface")
    drawing = drawings[0]
    if drawing["fields"]["#16316"]["value"] != shader:
        raise AssertionError("embedded Halftime shader changed")
    if drawing["fields"]["prevent_parent_from_sleeping#11002"]["value"] is not False:
        raise AssertionError("drawing must not keep the parent awake")
    drawing_connections = drawing["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    if len(drawing_connections) != 9:
        raise AssertionError("reviewed drawing ABI requires nine inputs")
    for index, expected_port in enumerate((0, 1)):
        fields = drawing_connections[index]["Object"]["fields"]
        if resolve(fields["source_component#248"]) is not state or fields["outport_index#249"]["value"] != expected_port:
            raise AssertionError("drawing vectors are wired to the wrong outputs")
    if any(
        entry["Object"]["fields"]["source_component#248"]["type"] != "NullObject"
        for entry in drawing_connections[2:]
    ):
        raise AssertionError("unused drawing inputs must remain disconnected")

    panel = next(item for item in objects if item["class_id"] == 1680)
    if [panel["fields"][key]["value"] for key in ("width#6232", "height#6233")] != [WIDTH, HEIGHT]:
        raise AssertionError("Halftime panel extent changed")
    grid = panel["fields"]["root_item#6212"]["value"]
    items = [entry["Object"] for entry in grid["fields"]["items#6221"]["value"]]
    if [item["class_id"] for item in items[:5]] != [1687, 1687, 1687, 1687, 5517]:
        raise AssertionError("native hits must remain below the opaque drawing")
    if any(item["class_id"] == 1713 for item in items):
        raise AssertionError("bottom value fields must remain hidden")
    native_labels = {
        item["fields"]["text#6219"]["value"]
        for item in items
        if item["class_id"] == 1683
    }
    if native_labels != {
        "-24", "-12", "0", "+12", "+24",
        "1", "2", "3", "4", "5",
        "PITCH", "BARS", "MIX", "FADE",
    }:
        raise AssertionError("native scale and control labels changed")
    if document["body"]["fields"]["prevent_sleep#14608"]["value"] is not False:
        raise AssertionError("Halftime must remain sleep-capable")
    return {
        "objects": len(objects),
        "nitro_components": 2,
        "nitro_inputs": 8,
        "nitro_outputs": 1,
        "panel_state_inputs": 6,
        "panel_state_outputs": 2,
        "drawing_surfaces": 1,
        "panel_grid": [WIDTH, HEIGHT],
        "bars_parameter": "integer 1..5",
        "status": "offline-verified",
    }


def build_candidate(output: Path, *, compiler_inputs: Path) -> dict:
    """Build, roundtrip, reparse, and validate the custom GUI candidate."""
    compiler = load(ROOT / "scripts" / "compiler_profiles.py", "halftime_compiler_profiles")
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    parser, _ = compiler.document_parser(inputs, profile)
    output.mkdir(parents=True, exist_ok=True)
    shell = document_format.shell()

    source_path = HERE / "halftime.nitro"
    source = source_path.read_text(encoding="utf-8")
    binary_path = output / "halftime.nitrobin"
    compiler_evidence = [compiler.compile_source(source_path, binary_path, compiler_inputs)]
    binary = binary_path.read_bytes()
    if lab.serialize_nitrobin(lab.decompile_nitrobin(binary)) != binary:
        raise AssertionError("compiled Halftime AST roundtrip changed bytes")
    panel_source_path = HERE / "panel_state.nitro"
    panel_binary_path = output / "panel_state.nitrobin"
    compiler_evidence.append(compiler.compile_source(panel_source_path, panel_binary_path, compiler_inputs))
    panel_binary = panel_binary_path.read_bytes()
    if lab.serialize_nitrobin(lab.decompile_nitrobin(panel_binary)) != panel_binary:
        raise AssertionError("compiled Halftime panel-state AST roundtrip changed bytes")
    graph = original_graph(source)
    shader = shader_source()
    candidate = transform(graph, shell, binary, panel_binary, shader)
    if candidate != transform(graph, shell, binary, panel_binary, shader):
        raise AssertionError("Halftime hybrid transform is not deterministic")
    report = validate(candidate, binary, panel_binary, shader)

    document_path = output / "halftime-hybrid.json"
    document_path.write_text(
        json.dumps(candidate, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    artifact = output / f"{legacy.DEVICE_NAME}.bwdevice"
    h.run([str(parser), "from-json", str(document_path), str(artifact)])
    h.run([str(parser), "roundtrip", str(artifact)])
    recovered = json.loads(h.run([str(parser), "to-json", str(artifact)]).stdout)
    validate(recovered, binary, panel_binary, shader)
    report.update(
        {
            "schema": 1,
            "name": legacy.DEVICE_NAME,
            "uuid": legacy.DEVICE_UUID,
            "artifact": str(artifact),
            "artifact_sha256": h.digest_file(artifact),
            "source_sha256": h.digest_file(source_path),
            "panel_state_sha256": h.digest_file(panel_source_path),
            "shader_sha256": h.digest_file(HERE / "panel.sksl"),
            "target": f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
            "compiler_evidence": compiler_evidence,
            "host_verification": "not-live-tested",
        }
    )
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    """CLI entry point for the custom GUI build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.out:
        print(json.dumps(build_candidate(arguments.out, compiler_inputs=arguments.compiler_inputs), indent=2))
        return 0
    from devices.common.standard_output import build_to_manifest
    print(json.dumps(build_to_manifest(HERE, build_candidate, arguments.compiler_inputs), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
