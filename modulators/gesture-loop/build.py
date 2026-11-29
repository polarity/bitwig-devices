#!/usr/bin/env python3
"""Build Gesture Loop from original local sources and structural contracts."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent
NAME = "Gesture Loop"
# Default text of the editable name field. A modulator slot is about 119 px
# wide; "Gesture Loop" was cut in a three-row field and wrapped in four rows.
LABEL = "Loops"
UUID = "d86736dc-9b9d-56c4-a5fd-5cb05d371359"
DESCRIPTION = "Record a free-running macro gesture and loop it without transport sync"
PAGE_SIZE = 256
PAGE_COUNT = 60
STATE_EVENT_TYPE = f"[ {PAGE_SIZE} x float ]"
# Original icons, embedded because a native resource name did not resolve for
# a passive image item in an earlier device (docs/DEV-NOTES.md, FILAR Dice).
ICONS = {
    # Nine pixels: a native toggle face is lower than its three-unit grid cell,
    # and a 15 px icon spilled over it in the host.
    "plus-minus": ('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9" viewBox="0 0 9 9">'
                   '<path d="M2 2.8h5M4.5 .5v4.6M2 7.6h5" fill="none" stroke="#d6d6d6" '
                   'stroke-width="1.1" stroke-linecap="round"/></svg>'),
}
REVISION = hashlib.sha1(b"https://github.com/polarity/bitwig.devices/modulators/gesture-loop/v3").hexdigest()



def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def editor_contracts() -> tuple[
    dict[str, dict[str, Any]], dict[str, dict[str, Any]], tuple[int, int]
]:
    """Load the reviewed portable panel and graph contracts used by the GUI editor."""
    panel = read_json(HERE / "panel.json")
    graph = read_json(HERE / "graph.json")
    expected_panel_types = {
        "mapping": "mapping-source",
        "label": "text-field",
        "bipolar": "toggle",
        "macro": "knob",
        "record": "trigger",
        "clear": "trigger",
        "bipolar-icon": "image",
        "surface": "drawing-surface",
    }
    items = panel.get("items")
    if panel.get("schemaVersion") != 1 or not isinstance(items, list):
        raise ValueError("Gesture Loop requires a panel-v1 editor contract")
    by_id = {item.get("id"): item for item in items if isinstance(item, dict)}
    if set(by_id) != set(expected_panel_types) or len(by_id) != len(items):
        raise ValueError("Gesture Loop panel item identity changed")
    for item_id, item_type in expected_panel_types.items():
        item = by_id[item_id]
        if item.get("type") != item_type:
            raise ValueError(f"Gesture Loop panel item {item_id!r} must use {item_type!r}")
        for field in ("x", "y", "width", "height"):
            if not isinstance(item.get(field), int):
                raise ValueError(f"Gesture Loop panel item {item_id!r} has invalid {field}")
        if not isinstance(item.get("properties"), dict):
            raise ValueError(f"Gesture Loop panel item {item_id!r} requires properties")

    components = graph.get("components")
    root_children = graph.get("rootChildren")
    if graph.get("schemaVersion") != 1 or not isinstance(components, list):
        raise ValueError("Gesture Loop requires a graph-v1 editor contract")
    graph_by_id = {
        component.get("id"): component
        for component in components
        if isinstance(component, dict)
    }
    if not isinstance(root_children, list) or root_children != list(graph_by_id):
        raise ValueError("Gesture Loop graph rootChildren must list every component in order")
    for component_id, component in graph_by_id.items():
        if not isinstance(component.get("x"), int) or not isinstance(component.get("y"), int):
            raise ValueError(f"Gesture Loop graph component {component_id!r} has invalid position")
    size = (panel.get("width"), panel.get("height"))
    if not all(isinstance(value, int) and 0 < value < 256 for value in size):
        raise ValueError("Gesture Loop panel requires byte-sized width and height")
    return by_id, graph_by_id, size


def panel_title(item: dict[str, Any], fallback: str) -> str:
    title = item["properties"].get("title", fallback)
    return title if isinstance(title, str) else fallback


def run_json(tool: Path, *arguments: str) -> dict[str, Any]:
    result = subprocess.run(
        [str(tool), *arguments], check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return json.loads(result.stdout)


def iter_objects(value: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield current-format objects in serialization order."""
    yield value
    for field in value.get("fields", {}).values():
        field_type = field.get("type")
        if field_type == "Object":
            yield from iter_objects(field["value"])
        elif field_type == "ObjectList":
            for entry in field.get("value", []):
                if "Object" in entry:
                    yield from iter_objects(entry["Object"])
        elif field_type == "StringToObjectMap":
            for _, entry in field.get("value", []):
                if entry.get("type") == "Object":
                    yield from iter_objects(entry["value"])


def iter_fields(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if isinstance(value.get("type"), str):
            yield value
        for nested in value.values():
            yield from iter_fields(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from iter_fields(nested)


def iter_compact_refs(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if set(value) == {"ObjectRef"} and isinstance(value["ObjectRef"], int):
            yield value
            return
        for nested in value.values():
            yield from iter_compact_refs(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from iter_compact_refs(nested)


def objects_by_class(body: dict[str, Any], class_name: str) -> list[dict[str, Any]]:
    return [item for item in iter_objects(body) if item.get("class_name") == class_name]


def one_object(body: dict[str, Any], class_name: str) -> dict[str, Any]:
    found = objects_by_class(body, class_name)
    if len(found) != 1:
        raise ValueError(f"expected one {class_name}, found {len(found)}")
    return found[0]


def scalar(type_name: str, value: Any) -> dict[str, Any]:
    return {"type": type_name, "value": value}


def object_value(value: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Object", "value": value}


def object_ref(target: dict[str, Any], pending: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    field = {"type": "ObjectRef", "value": 0}
    pending.append((field, target))
    return field


def remember_existing_refs(body: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    objects = list(iter_objects(body))
    pending: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for field in iter_fields(body):
        if field.get("type") != "ObjectRef":
            continue
        index = field.get("value")
        if not isinstance(index, int) or index < 1 or index > len(objects):
            raise ValueError(f"invalid object reference: {index}")
        pending.append((field, objects[index - 1]))
    for entry in iter_compact_refs(body):
        index = entry["ObjectRef"]
        if index < 1 or index > len(objects):
            raise ValueError(f"invalid compact object reference: {index}")
        pending.append((entry, objects[index - 1]))
    return pending


def resolve_refs(body: dict[str, Any], pending: list[tuple[dict[str, Any], dict[str, Any]]]) -> None:
    objects = list(iter_objects(body))
    numbers = {id(item): index for index, item in enumerate(objects, 1)}
    for field, target in pending:
        try:
            field["value"] = numbers[id(target)]
        except KeyError as error:
            raise ValueError("an object reference target was removed") from error
    expected = set(range(1, len(objects) + 1))
    references = {
        field["value"] for field in iter_fields(body) if field.get("type") == "ObjectRef"
    }
    if not references <= expected:
        raise ValueError("renumbering left an invalid object reference")


def layout(width: int, height: int, x: int, y: int) -> dict[str, Any]:
    return {
        "class_id": 1694,
        "class_name": "grid_panel_item_layout_settings",
        "fields": {
            "width#6217": scalar("Byte", width),
            "height#6218": scalar("Byte", height),
            "x#6215": scalar("Byte", x),
            "y#6216": scalar("Byte", y),
        },
    }


def set_desktop_position(component: dict[str, Any], x: int, y: int) -> None:
    desktop = component["fields"]["settings#6194"]["value"]["fields"]["desktop_settings#612"]["value"]
    desktop["fields"]["x#17"] = scalar("Int16", x)
    desktop["fields"]["y#18"] = scalar("Int16", y)


def make_connection(
    source: dict[str, Any],
    outport: int,
    pending: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    inline: bool = False,
) -> dict[str, Any]:
    source_field = object_value(source) if inline else object_ref(source, pending)
    return {
        "Object": {
            "class_id": 105,
            "class_name": "inport_connection",
            "fields": {
                "source_component#248": source_field,
                "outport_index#249": scalar("Byte", outport),
                "unconnected_value#6443": scalar("Double", 0.0),
            },
        }
    }


def configure_trigger(template: dict[str, Any], name: str, short_name: str, x: int, y: int) -> dict[str, Any]:
    trigger = copy.deepcopy(template)
    fields = trigger["fields"]
    fields["preset_identifier#701"] = scalar("String", f"GESTURE_LOOP_{name.upper()}")
    fields["name#374"] = scalar("String", name)
    fields["short_name#821"] = scalar("String", short_name)
    fields["should_inherit_name#10561"] = scalar("Bool", False)
    fields["settings#6194"]["value"]["fields"]["is_polyphonic#615"] = scalar("Bool", False)
    set_desktop_position(trigger, x, y)
    return trigger


def configure_port(template: dict[str, Any], name: str, index: int, kind: int, is_input: bool,
                   channel_count: int, event_size: int, event_type: str) -> dict[str, Any]:
    port = copy.deepcopy(template)
    fields = port["fields"]
    fields["name#8557"] = scalar("String", name)
    fields["desc#8558"] = scalar("String", "")
    fields["channel_count#8559"] = scalar("Byte", channel_count)
    fields["index#8560"] = scalar("Byte", index)
    fields["kind#8561"] = scalar("Byte", kind)
    fields["is_input#8562"] = scalar("Bool", is_input)
    fields["is_double_precision#10071"] = scalar("Bool", False)
    fields["is_compressed_mask#8563"] = scalar("Int32", 0xFFFFFF)
    fields["is_compressable#8564"] = scalar("Bool", False)
    fields["event_size#8565"] = scalar("Int32" if event_size > 255 else "Byte", event_size)
    fields["event_type#8566"] = scalar("String", event_type)
    return port


def make_trigger_item(
    trigger: dict[str, Any],
    item: dict[str, Any],
    fallback_title: str,
    pending: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    return {
        "Object": {
            "class_id": 1880,
            "class_name": "trigger_panel_item",
            "fields": {
                "layout_settings#6226": object_value(layout(
                    item["width"], item["height"], item["x"], item["y"]
                )),
                "is_visible#6309": scalar("Bool", bool(item["properties"].get("visible", True))),
                "is_enabled#6310": scalar("Bool", True),
                "tooltip_text#6867": scalar("String", ""),
                "help_id#10543": scalar("String", ""),
                "help_location#10546": scalar("Byte", 0),
                "data_model#6220": object_ref(trigger, pending),
                "attribute_id#11012": scalar("Byte", 255),
                "title#6241": scalar("WideString", panel_title(item, fallback_title)),
                "style#6694": scalar("Byte", 0),
            },
        }
    }


def make_image_item(item: dict[str, Any]) -> dict[str, Any]:
    """Passive embedded SVG; the field set follows a host-written modulator."""
    return {
        "Object": {
            "class_id": 1719,
            "class_name": "image_panel_item",
            "fields": {
                "layout_settings#6226": object_value(layout(
                    item["width"], item["height"], item["x"], item["y"]
                )),
                "is_visible#6309": scalar("Bool", bool(item["properties"].get("visible", True))),
                "is_enabled#6310": scalar("Bool", True),
                "tooltip_text#6867": scalar("String", ""),
                "help_id#10543": scalar("String", ""),
                "help_location#10546": scalar("Byte", 0),
                "horizontal_alignment#6400": scalar("Byte", 1),
                "vertical_alignment#6401": scalar("Byte", 1),
                "filename#6258": scalar("String", ""),
                "svg_data#6259": scalar("String", ICONS[item["properties"]["icon"]]),
                "color#6521": scalar("Byte", 6),
                "scale#6767": scalar("Double", 1.0),
                "opacity#6768": scalar("Double", 1.0),
            },
        }
    }


DESIGN_SCALE = 8  # design pixels per panel grid unit


def shader_source(panel_items: dict[str, dict[str, Any]]) -> str:
    """Return the original shader with geometry generated from panel.json."""
    surface = panel_items["surface"]

    def centre(rect: dict[str, Any]) -> tuple[float, float]:
        return ((rect["x"] - surface["x"] + rect["width"] / 2) * DESIGN_SCALE,
                (rect["y"] - surface["y"] + rect["height"] / 2) * DESIGN_SCALE)

    record, clear = panel_items["record"], panel_items["clear"]
    display = surface["properties"]["display"]
    if (record["width"], record["height"]) != (clear["width"], clear["height"]):
        raise ValueError("Gesture Loop drawn buttons must share one size")
    definitions = [
        f"const float2 DESIGN_SIZE = float2({surface['width'] * DESIGN_SCALE}., "
        f"{surface['height'] * DESIGN_SCALE}.);",
        "const float2 RECORD_CENTER = float2({:.1f}, {:.1f});".format(*centre(record)),
        "const float2 CLEAR_CENTER = float2({:.1f}, {:.1f});".format(*centre(clear)),
        f"const float BUTTON_HALF = {min(record['width'], record['height']) * DESIGN_SCALE / 2:.1f};",
        "const float2 DISPLAY_CENTER = float2({:.1f}, {:.1f});".format(*centre(display)),
        f"const float2 DISPLAY_HALF = float2({display['width'] * DESIGN_SCALE / 2:.1f}, "
        f"{display['height'] * DESIGN_SCALE / 2:.1f});",
    ]
    return "\n".join(definitions) + "\n" + (HERE / "panel.sksl").read_text(encoding="utf-8")


def make_panel_state(
    nitro: dict[str, Any],
    nitro_template: dict[str, Any],
    port_template: dict[str, Any],
    panel_ast: bytes,
    pending: list[tuple[dict[str, Any], dict[str, Any]]],
    x: int,
    y: int,
) -> dict[str, Any]:
    """Tiny Nitro atom that widens the two display signals to `f32<4>`."""
    state = copy.deepcopy(nitro_template)
    fields = state["fields"]
    settings = fields["settings#6194"]["value"]["fields"]
    settings["inport_connections#614"] = {
        "type": "ObjectList",
        "value": [make_connection(nitro, 1, pending), make_connection(nitro, 0, pending)],
    }
    settings["is_polyphonic#615"] = scalar("Bool", False)
    set_desktop_position(state, x, y)
    fields["code_storage#10421"] = scalar("ByteArray", list(b"\0" + panel_ast))
    fields["is_code_storage_binary_ast#14616"] = scalar("Bool", True)
    fields["use_code_path#11360"] = scalar("Bool", False)
    fields["nitro_properties#9972"] = {"type": "ObjectList", "value": []}
    fields["nitro_inputs#15756"] = {"type": "ObjectList", "value": [
        {"Object": configure_port(port_template, "recording", 0, 1, True, 1, 0, "")},
        {"Object": configure_port(port_template, "level", 1, 1, True, 1, 0, "")},
    ]}
    fields["nitro_outputs#15757"] = {"type": "ObjectList", "value": [
        {"Object": configure_port(port_template, "ui_state", 0, 1, False, 4, 0, "")},
        {"Object": configure_port(port_template, "ui_level", 1, 1, False, 4, 0, "")},
    ]}
    return state


def make_drawing(
    state: dict[str, Any],
    pending: list[tuple[dict[str, Any], dict[str, Any]]],
    shader: str,
    x: int,
    y: int,
) -> dict[str, Any]:
    """Shader drawing atom; field set as in the host-accepted hybrid devices.

    Input 0 feeds `audioLow`, input 1 `audioMedium`; both must be four-lane
    outputs. The remaining lanes of the nine-input drawing ABI stay
    disconnected.
    """
    def unconnected() -> dict[str, Any]:
        return {"Object": {"class_id": 105, "class_name": "inport_connection", "fields": {
            "source_component#248": {"type": "NullObject"},
            "outport_index#249": scalar("Byte", 0),
            "unconnected_value#6443": scalar("Double", 0.0),
        }}}

    connections = [make_connection(state, 0, pending), make_connection(state, 1, pending)]
    connections += [unconnected() for _ in range(7)]
    return {
        "class_id": 5512,
        "class_name": "",
        "fields": {
            "settings#6194": object_value({
                "class_id": 236,
                "class_name": "component_settings",
                "fields": {
                    "desktop_settings#612": object_value({
                        "class_id": 17,
                        "class_name": "desktop_settings",
                        "fields": {
                            "x#17": scalar("Int16", x),
                            "y#18": scalar("Int16", y),
                            "color#19": scalar("Color", [0.49803925, 0.49803925, 0.49803925, 1.0]),
                        },
                    }),
                    "inport_connections#614": {"type": "ObjectList", "value": connections},
                    "is_polyphonic#615": scalar("Bool", False),
                },
            }),
            "channel_count#607": scalar("Byte", 0),
            "name#374": scalar("String", ""),
            "prevent_parent_from_sleeping#11002": scalar("Bool", False),
            "preset_identifier#701": scalar("String", "GESTURE_LOOP_DRAWING"),
            "#16316": scalar("WideString", shader),
        },
    }


def make_surface_item(
    drawing: dict[str, Any],
    item: dict[str, Any],
    pending: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    return {
        "Object": {
            "class_id": 5517,
            "class_name": "",
            "fields": {
                "layout_settings#6226": object_value(layout(
                    item["width"], item["height"], item["x"], item["y"]
                )),
                "is_visible#6309": scalar("Bool", True),
                "is_enabled#6310": scalar("Bool", True),
                "tooltip_text#6867": scalar("String", ""),
                "help_id#10543": scalar("String", ""),
                "help_location#10546": scalar("Byte", 0),
                "data_model#6220": object_ref(drawing, pending),
            },
        }
    }


def build_document(
    shell: dict[str, Any],
    templates: dict[str, Any],
    ast: bytes,
    panel_ast: bytes,
    panel_items: dict[str, dict[str, Any]],
    graph_components: dict[str, dict[str, Any]],
    panel_size: tuple[int, int],
) -> dict[str, Any]:
    document = copy.deepcopy(shell)
    body = document["body"]
    pending = remember_existing_refs(body)
    knob = one_object(body, "bipolar_toggleable_decimal_value_atom")
    source = knob["fields"]["associated_modulation_source#6846"]["value"]
    trigger_template = objects_by_class(templates["body"], "trigger_atom")[0]
    nitro_template = objects_by_class(templates["body"], "nitro_atom")[0]
    port_template = objects_by_class(templates["body"], "nitro_port_info")[0]

    record_title = panel_title(panel_items["record"], "") or "REC"
    clear_title = panel_title(panel_items["clear"], "") or "CLR"
    record_position = graph_components["record"]
    clear_position = graph_components["clear"]
    record = configure_trigger(
        trigger_template, "Record", record_title, record_position["x"], record_position["y"]
    )
    clear = configure_trigger(
        trigger_template, "Clear", clear_title, clear_position["x"], clear_position["y"]
    )
    nitro = copy.deepcopy(nitro_template)
    # Original construction of the native persistent float-array component.
    # Its event input is a feedback boundary and its output supplies recalled data.
    state_position = graph_components["recording-state"]
    recording_states = []
    for page in range(PAGE_COUNT):
        recording_state = {
            "class_id": 1870,
            "class_name": "data_array_component",
            "fields": {
                "settings#6194": object_value({
                    "class_id": 236, "class_name": "component_settings",
                    "fields": {
                        "desktop_settings#612": object_value({
                            "class_id": 17, "class_name": "desktop_settings", "fields": {
                                "x#17": scalar("Int16", state_position["x"]),
                                "y#18": scalar("Int16", state_position["y"]),
                            },
                        }),
                        "inport_connections#614": {"type": "ObjectList", "value": [
                            make_connection(nitro, 2 + page, pending),
                        ]},
                        "is_polyphonic#615": scalar("Bool", False),
                    },
                }),
                "preset_identifier#6614": scalar("String", f"GESTURE_LOOP_RECORDING_V1_{page:02d}"),
                "data#6609": scalar("FloatArray", [0.0] * PAGE_SIZE),
                "data_size#6613": scalar("Int32", PAGE_SIZE),
            },
        }
        recording_states.append(recording_state)
    nf = nitro["fields"]
    nf["settings#6194"]["value"]["fields"]["inport_connections#614"] = {
        "type": "ObjectList",
        "value": [
            make_connection(knob, 0, pending),
            make_connection(record, 0, pending, inline=True),
            make_connection(clear, 0, pending, inline=True),
            *[make_connection(state, 0, pending, inline=True) for state in recording_states],
        ],
    }
    nf["settings#6194"]["value"]["fields"]["is_polyphonic#615"] = scalar("Bool", False)
    nitro_position = graph_components["gesture-loop"]
    set_desktop_position(nitro, nitro_position["x"], nitro_position["y"])
    nf["channel_count#607"] = scalar("Byte", 0)
    nf["oversampling#608"] = scalar("Byte", 0)
    nf["code_path#11357"] = scalar("String", "")
    nf["code_storage#10421"] = scalar("ByteArray", list(b"\0" + ast))
    nf["is_code_storage_binary_ast#14616"] = scalar("Bool", True)
    nf["use_code_path#11360"] = scalar("Bool", False)
    nf["fft_order#6567"] = scalar("Byte", 0)
    nf["nitro_properties#9972"] = {"type": "ObjectList", "value": []}
    nf["nitro_inputs#15756"] = {
        "type": "ObjectList",
        "value": [
            {"Object": configure_port(port_template, "control", 0, 1, True, 1, 0, "")},
            {"Object": configure_port(port_template, "record", 1, 2, True, 0, 0, "void")},
            {"Object": configure_port(port_template, "clear", 2, 2, True, 0, 0, "void")},
            *[{"Object": configure_port(port_template, f"restore[{page}]", 3 + page, 3, True, 1, 0, "")}
              for page in range(PAGE_COUNT)],
        ],
    }
    nf["nitro_outputs#15757"] = {
        "type": "ObjectList",
        "value": [
            {"Object": configure_port(port_template, "out", 0, 1, False, 1, 0, "")},
            {"Object": configure_port(port_template, "recording", 1, 1, False, 1, 0, "")},
            *[{"Object": configure_port(port_template, f"saved[{page}]", 2 + page, 2, False, 0, PAGE_SIZE * 4, STATE_EVENT_TYPE)}
              for page in range(PAGE_COUNT)],
        ],
    }

    source_settings = source["fields"]["settings#6194"]["value"]["fields"]
    source_settings["inport_connections#614"] = {
        "type": "ObjectList", "value": [make_connection(nitro, 0, pending, inline=True)]
    }
    source_settings["is_polyphonic#615"] = scalar("Bool", False)
    knob["fields"]["settings#6194"]["value"]["fields"]["is_polyphonic#615"] = scalar("Bool", False)

    knob_position = graph_components["macro"]
    source_position = graph_components["modulation-source"]
    drawing_position = graph_components["panel-drawing"]
    set_desktop_position(knob, knob_position["x"], knob_position["y"])
    set_desktop_position(source, source_position["x"], source_position["y"])
    state_position = graph_components["panel-state"]
    panel_state = make_panel_state(nitro, nitro_template, port_template, panel_ast, pending,
                                   state_position["x"], state_position["y"])
    drawing = make_drawing(panel_state, pending, shader_source(panel_items),
                           drawing_position["x"], drawing_position["y"])
    children = body["fields"]["child_components#173"]["value"]
    # Bitwig schedules only components registered in the root child list. The
    # modulation source is serialized inside the Macro atom and the Nitro atom
    # inside the source's connection, so each needs an explicit reference here;
    # without the source entry the mapping button and the loop output stay dead.
    # Native array components provide the event feedback boundary for state.
    for target in (record, clear, nitro, *recording_states, source):
        entry = {"ObjectRef": 0}
        children.append(entry)
        # ObjectList references use their compact representation rather than a typed field.
        pending.append((entry, target))
    children.append({"Object": panel_state})
    children.append({"Object": drawing})

    main_panel = [item for item in objects_by_class(body, "panel")
                  if item["fields"].get("name#6211", {}).get("value") == "Main"][0]
    items = main_panel["fields"]["root_item#6212"]["value"]["fields"]["items#6221"]["value"]
    mapping = next(entry for entry in items if entry["Object"].get("class_name") == "mapping_source_panel_item")
    label = next(entry for entry in items if entry["Object"].get("class_name") == "text_field_panel_item")
    bipolar = next(entry for entry in items if entry["Object"].get("class_name") == "toggle_button_panel_item")
    knob_item = next(entry for entry in items if entry["Object"].get("class_name") == "knob_panel_item")
    def apply_panel_item(target: dict[str, Any], contract_id: str) -> None:
        spec = panel_items[contract_id]
        fields = target["Object"]["fields"]
        fields["layout_settings#6226"] = object_value(layout(
            spec["width"], spec["height"], spec["x"], spec["y"]
        ))
        fields["is_visible#6309"] = scalar(
            "Bool", bool(spec["properties"].get("visible", True))
        )

    apply_panel_item(label, "label")
    one_object(body, "string_panel_value")["fields"]["value#6391"] = scalar("String", LABEL)
    label["Object"]["fields"]["help_id#10543"] = scalar("String", "")
    apply_panel_item(knob_item, "macro")
    # An empty title with knob style 0 is the unlabeled form a host-written
    # modulator uses; the previous style 3 printed the parameter name.
    knob_item["Object"]["fields"]["title#6241"] = scalar("String", "")
    knob_item["Object"]["fields"]["knob_style#7055"] = scalar("Byte", 0)
    apply_panel_item(bipolar, "bipolar")
    bipolar["Object"]["fields"]["title#6241"] = scalar(
        "String", panel_title(panel_items["bipolar"], "")
    )
    apply_panel_item(mapping, "mapping")
    main_panel["fields"]["width#6232"] = scalar("Byte", panel_size[0])
    main_panel["fields"]["height#6233"] = scalar("Byte", panel_size[1])
    # The two triggers are invisible hit areas below the opaque drawing, which
    # paints their faces; knob, toggle and mapping button stay native on top.
    # A modulator shows 17x17 grid units; a taller main panel is clipped.
    items[:] = [
        label,
        make_trigger_item(record, panel_items["record"], "", pending),
        make_trigger_item(clear, panel_items["clear"], "", pending),
        make_surface_item(drawing, panel_items["surface"], pending),
        knob_item,
        bipolar,
        mapping,
        make_image_item(panel_items["bipolar-icon"]),
    ]

    metadata = document["metadata"]["fields"]
    metadata.update({
        "creator": scalar("String", "Robert"),
        "device_category": scalar("String", "Interface"),
        "device_creator": scalar("String", "Robert"),
        "device_description": scalar("String", DESCRIPTION),
        "device_id": scalar("String", f"modulator:{UUID}"),
        "device_name": scalar("String", NAME),
        "device_uuid": scalar("Uuid", UUID),
        "is_polyphonic": scalar("Bool", False),
        "revision_id": scalar("String", REVISION),
        "revision_no": scalar("Int32", 3),
        "tags": scalar("String", "gesture loop macro recorder"),
        "type": scalar("String", "application/bitwig-modulator"),
    })
    bf = body["fields"]
    bf["device_revision#13647"] = scalar("Byte", 3)
    bf["device_UUID#6369"] = scalar("Uuid", UUID)
    bf["device_name#6370"] = scalar("String", NAME)
    bf["description#6371"] = scalar("String", DESCRIPTION)
    bf["creator#6372"] = scalar("String", "Robert")
    bf["category#6375"] = scalar("String", "Interface")
    bf["can_be_polyphonic#6707"] = scalar("Bool", False)
    bf["should_be_polyphonic_by_default#6724"] = scalar("Bool", False)
    for component in iter_objects(body):
        settings = component.get("fields", {}).get("settings#6194")
        if settings and settings.get("type") == "Object":
            poly = settings["value"].get("fields", {}).get("is_polyphonic#615")
            if poly:
                poly.update(type="Bool", value=False)

    # Resolve typed references and compact ObjectList references together.
    objects = list(iter_objects(body))
    numbers = {id(item): index for index, item in enumerate(objects, 1)}
    typed_pending = [(field, target) for field, target in pending if "type" in field]
    compact_pending = [(field, target) for field, target in pending if "ObjectRef" in field]
    resolve_refs(body, typed_pending)
    for entry, target in compact_pending:
        entry["ObjectRef"] = numbers[id(target)]

    if any(item.get("class_name") == "label_panel_item" for item in iter_objects(main_panel)):
        raise AssertionError("factory per-voice marker survived")
    return document


def load_asts() -> tuple[bytes, bytes]:
    spec = importlib.util.spec_from_file_location("gesture_loop_nitro_ast", HERE / "nitro_ast.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Nitro AST builder")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    from bitwig_nitro import decompile_nitrobin, serialize_nitrobin

    payloads = []
    for build_tree in (module.build_ast, module.build_panel_ast):
        payload = serialize_nitrobin(build_tree())
        if serialize_nitrobin(decompile_nitrobin(payload)) != payload:
            raise AssertionError("original Nitro AST is not byte-stable")
        payloads.append(payload)
    return payloads[0], payloads[1]


def build(out_dir: Path, compiler_inputs: Path | None = None) -> dict[str, Any]:
    shell_spec = importlib.util.spec_from_file_location("gesture_loop_current_format", HERE / "current_format.py")
    if shell_spec is None or shell_spec.loader is None:
        raise RuntimeError("cannot load local document constructors")
    shell = importlib.util.module_from_spec(shell_spec)
    shell_spec.loader.exec_module(shell)
    parser = (ROOT / "tools/document_codec/target/release" /
              ("bwmodule-parser.exe" if os.name == "nt" else "bwmodule-parser")).resolve()
    if not parser.is_file():
        raise FileNotFoundError(f"Build tools/document_codec locally first: {parser}")
    ast, panel_ast = load_asts()
    target_version = "6.1.3"
    out_dir.mkdir(parents=True, exist_ok=True)
    if compiler_inputs is not None:
        from scripts import compiler_profiles as compiler

        _, profile = compiler.validate_inputs(compiler_inputs)
        target_version = profile["version"]
        if target_version != "6.1.3":
            compiler.require_target(profile, {"bitwigVersion": "6.1.7", "platform": "windows-x86_64"})
        payloads = []
        for source, baseline in zip(("gesture_loop.nitro", "gesture_loop_panel.nitro"), (ast, panel_ast), strict=True):
            compiled = out_dir / f"{Path(source).stem}.nitrobin"
            compiler.compile_source(HERE / source, compiled, compiler_inputs)
            payload = compiled.read_bytes()
            if compiler.unpack_ast(payload, profile) != baseline:
                raise AssertionError(f"The {target_version} AST differs from the gated source: {source}")
            payloads.append(payload)
        ast, panel_ast = payloads
    panel_items, graph_components, panel_size = editor_contracts()
    document = build_document(shell.modulator_shell(), shell.component_templates(), ast, panel_ast,
                              panel_items, graph_components, panel_size)
    document["metadata"]["fields"]["application_version_name"] = scalar("String", target_version)
    ast_path = out_dir / "gesture_loop.nitrobin"
    json_path = out_dir / "gesture-loop.document.json"
    output = out_dir / "Gesture Loop.bwmodulator"
    ast_path.write_bytes(ast)
    json_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    subprocess.run([str(parser), "from-json", str(json_path), str(output)], check=True)
    subprocess.run([str(parser), "roundtrip", str(output)], check=True,
                   capture_output=True)
    verified = run_json(parser, "to-json", str(output))
    vf = verified["metadata"]["fields"]
    if vf["device_uuid"]["value"] != UUID or vf["device_name"]["value"] != NAME:
        raise AssertionError("built document identity does not match Gesture Loop")
    nitros = objects_by_class(verified["body"], "nitro_atom")
    if len(nitros) != 2:
        raise AssertionError(f"expected the loop and panel-state Nitro atoms, found {len(nitros)}")
    storages = sorted(bytes(item["fields"]["code_storage#10421"]["value"]) for item in nitros)
    if storages != sorted((b"\0" + ast, b"\0" + panel_ast)) or any(
        item["fields"]["is_code_storage_binary_ast#14616"]["value"] is not True for item in nitros
    ):
        raise AssertionError("built document lost an original binary Nitro AST")
    if len(objects_by_class(verified["body"], "trigger_atom")) != 2:
        raise AssertionError("built document does not contain exactly REC and Clear")
    first = output.read_bytes()
    second = out_dir / "Gesture Loop.determinism-check.bwmodulator"
    try:
        subprocess.run([str(parser), "from-json", str(json_path), str(second)], check=True)
        if first != second.read_bytes():
            raise AssertionError("local document serialization is not deterministic")
    finally:
        second.unlink(missing_ok=True)
    receipt = {
        "schemaVersion": 1,
        "name": NAME,
        "uuid": UUID,
        "targetVersion": target_version,
        "output": str(output.relative_to(ROOT)).replace("\\", "/"),
        "outputSha256": sha256(first),
        "documentParserSha256": sha256(parser.read_bytes()),
        "nitroAstSha256": sha256(ast),
        "serializationFormat": 2,
        "hostVerified": False,
        "registryPath": "modulators/My Modulators/Gesture Loop.bwmodulator",
    }
    (out_dir / "build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument("--output", type=Path, help="exact artifact path; default is the manifest path")
    parser.add_argument("--compiler-inputs", type=Path,
                        help="compile with an exact 6.1.3 or Windows 6.1.7 compiler profile")
    args = parser.parse_args()
    if args.out and not args.output:
        print(json.dumps(build(args.out.resolve(), args.compiler_inputs), indent=2))
        return 0
    from devices.common.standard_output import manifest_output, staged
    output = args.output.resolve() if args.output else manifest_output(HERE)
    if args.compiler_inputs and not args.output:
        from scripts import compiler_profiles as compiler, project_contracts

        _, profile = compiler.validate_inputs(args.compiler_inputs)
        project = project_contracts.load_for(HERE, profile["platform"], profile["version"])
        if project is None:
            parser.error("no workspace contract for the selected compiler")
        compiler.require_target(profile, project["target"])
        output = HERE / project["output"]["path"]
    with staged(output) as staging:
        receipt = build(Path(staging), args.compiler_inputs)
        output.write_bytes((Path(staging) / "Gesture Loop.bwmodulator").read_bytes())
    receipt = {key: value for key, value in receipt.items()
               if not (isinstance(value, str) and ".staging-" in value)}
    receipt["artifact"] = str(output)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
