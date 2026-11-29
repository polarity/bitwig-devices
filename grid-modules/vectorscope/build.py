#!/usr/bin/env python3
"""Build the original Vectorscope Grid module."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import compiler_profiles as compiler  # noqa: E402
import project_contracts  # noqa: E402
from devices.common import document_graph as graph  # noqa: E402
from devices.common.grid_module import (  # noqa: E402
    GRID_INSPECTOR_WIDTH, SIGNAL_COLOR, Jack, connected, control, help_fields, jack_atom, owned, panel_item, settings,
)
from devices.common.hybrid_controls import compiled_ports, make_port  # noqa: E402
from devices.common.panel_helpers import connection, grid_layout, obj, value as v  # noqa: E402
from devices.common.source_shell import nitro_port  # noqa: E402


DEFAULT_PERSISTENCE = 0.008
WIDTH, HEIGHT = 53, 53
HEADER_HEIGHT = 7
MIN_PLOT_HEIGHT = 28
SORT_ORDER = 9
REVISION = 10
JACKS = (Jack("X", "X / Stereo In"), Jack("Y", "Y"), Jack("HUE", "Hue"))


def binding(ids, atom):
    return {"data_model#6220": v("ObjectRef", ids[id(atom)]), "attribute_id#11012": v("Byte", 255)}


def grid_items(items, **fields):
    return obj(1681, "grid_panel_item", {
        "items#6221": owned(items), "border_style#6228": v("Byte", 0),
        "show_title#6243": v("Bool", False), **fields,
    })


def panel(name, width, height, root, *, resizable=False):
    return obj(1680, "panel", {
        "name#6211": v("String", name), "root_item#6212": v("Object", root),
        "width#6232": v("Byte", width), "height#6233": v("Byte", height),
        "width_is_resizeable#10404": v("Bool", resizable), "height_is_resizeable#10405": v("Bool", resizable),
        "expressions#6277": owned([]),
    })


def label(text, layout, *, align=1):
    return obj(1683, "label_panel_item", {
        "layout_settings#6226": layout, "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "text#6219": v("String", text), "color#6520": v("Int16", 6),
        "horizontal_alignment#6400": v("Byte", align), "vertical_alignment#6401": v("Byte", 1),
    })


def box_layout(width, height, *, expand_width=True, expand_height=False):
    return v("Object", obj(1695, "box_panel_item_layout_settings", {
        "width#6217": v("Byte", width), "height#6218": v("Byte", height),
        "expand_width#7552": v("Bool", expand_width), "expand_height#7553": v("Bool", expand_height),
    }))


def main_panel(name, ids, jacks, drawings, help_text):
    controls = (
        ("X", "vectorscope.x", 7, 0, 4, 3),
        ("Y", "vectorscope.y", 7, 0, 4, 3),
        ("Hue", "vectorscope.hue", 10, 6, 1, 5),
        ("Thru", "vectorscope.thru", 9, 5, 0, 5),
    )
    slots = []
    for jack, (caption, key, width, port_x, caption_x, caption_width) in zip(jacks, controls, strict=True):
        item = panel_item(2001, "port_panel_item", (port_x, 1, 4, 5), binding(ids, jack) | {
            "title#6241": v("String", ""), **help_fields(help_text, key, 3),
            "related_attenuator#10547": v("NullObject"),
        })
        caption_layout = v("Object", grid_layout(caption_x, 0, caption_width, HEADER_HEIGHT))
        slots.append(grid_items([item, label(caption, caption_layout)],
                                **{"layout_settings#6226": box_layout(width, HEADER_HEIGHT, expand_width=False)}))
    title = label(name, box_layout(WIDTH - sum(control[2] for control in controls), HEADER_HEIGHT))
    header = obj(1679, "box_panel_item", {
        "layout_settings#6226": box_layout(WIDTH, HEADER_HEIGHT),
        "items#6221": owned([*slots[:2], title, *slots[2:]]),
        "is_horizontal#6209": v("Bool", True), "include_gap#9821": v("Bool", False),
        "border_style#6228": v("Byte", 0),
    })
    layers = [obj(5517, "", {
        "layout_settings#6226": v("Object", obj(1803, "stack_panel_item_layout_settings", {
            "width#6217": v("Int16", WIDTH), "height#6218": v("Int16", MIN_PLOT_HEIGHT),
        })),
        "data_model#6220": v("ObjectRef", ids[id(drawing)]),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
    }) for drawing in drawings]
    plot = obj(1802, "stack_panel_item", {
        "layout_settings#6226": box_layout(WIDTH, MIN_PLOT_HEIGHT, expand_height=True),
        "items#6221": owned(layers), "border_style#6228": v("Byte", 0),
        **help_fields(help_text, "vectorscope.display"),
    })
    root = obj(1679, "box_panel_item", {
        "items#6221": owned([header, plot]), "is_horizontal#6209": v("Bool", False),
        "include_gap#9821": v("Bool", False), "border_style#6228": v("Byte", 1),
    })
    return panel("Main", WIDTH, HEIGHT, root, resizable=True)


def inspector_panel(ids, persistence, stereo, blur, stretch, help_text):
    items = []
    for y, atom, caption, key in (
        (1, persistence, "Persistence", "vectorscope.persistence"),
        (10, blur, "Motion Blur", "vectorscope.motion_blur"),
    ):
        items.extend([
            panel_item(1687, "knob_panel_item", (1, y, 9, 8), binding(ids, atom) | {
                "title#6241": v("String", ""), "knob_size#6223": v("Byte", 1),
                "show_value_popup#10569": v("Bool", True), **help_fields(help_text, key),
            }),
            label(caption, v("Object", grid_layout(11, y, GRID_INSPECTOR_WIDTH - 13, 8)), align=0),
        ])
    for y, atom, caption, key in (
        (20, stereo, "Stereo Input", "vectorscope.stereo_input"),
        (29, stretch, "Stretch", "vectorscope.stretch"),
    ):
        items.append(panel_item(1702, "toggle_button_panel_item", (2, y, GRID_INSPECTOR_WIDTH - 4, 7), binding(ids, atom) | {
            "title#6241": v("String", caption), "style#6240": v("Byte", 0),
            "label_style#6267": v("Byte", 0), "color#7527": v("Int16", SIGNAL_COLOR),
            **help_fields(help_text, key),
        }))
    return panel("Inspector", GRID_INSPECTOR_WIDTH, 38, grid_items(items))


def nitro_atom(payload, profile, y, links):
    _, signature = compiled_ports(compiler.unpack_ast(payload, profile), grid_abi=True)
    return obj(1721, "nitro_atom", {
        "settings#6194": settings(36, y, links),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "code_path#11357": v("String", ""), "code_storage#10421": v("ByteArray", [0, *payload]),
        "is_code_storage_binary_ast#14616": v("Bool", True), "use_code_path#11360": v("Bool", False),
        "fft_order#6567": v("Byte", 0), "nitro_properties#9972": owned([]),
        **{key: v("ObjectList", [make_port(nitro_port(kind=1, channels=1, output=not direction), spec)
                                 for spec in signature[direction]])
           for direction, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757"))},
    })


def object_ids(body):
    return {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}


def document(project, payloads, shaders, profile, help_text):
    identity = project["identity"]
    uuid, name = identity["uuid"], project["name"]
    category, creator = identity["category"], identity["creator"]
    description = project["presentation"]["description"]
    tags = "display vectorscope oscilloscope XY stereo lissajous phosphor"

    jacks = [jack_atom(jack, 36 + i * 76, 84) for i, jack in enumerate(JACKS)]
    stereo = control("STEREO_INPUT", "Stereo Input", 36, False)
    stretch = control("STRETCH", "Stretch", 264, False)
    persistence = control("PERSISTENCE", "Persistence", 112, DEFAULT_PERSISTENCE,
                          minimum=.002, maximum=.040, unit=3, smoothing=False)
    blur_time = control("MOTION_BLUR", "Motion Blur", 188, 0.0, maximum=10.0, unit=3, smoothing=False)
    for atom in (persistence, blur_time):
        for key in ("allow_automation#7489", "allow_modulation#7490"):
            atom["fields"][key] = v("Bool", False)
    feeder = nitro_atom(payloads[0], profile, 284, [connected(atom) for atom in [*jacks, blur_time, stereo, stretch]])
    thru = jack_atom(Jack("THRU", "Stereo Thru"), 36, 384, feeder)
    body = obj(1904, "generic_module", {
        "settings#6194": v("NullObject"), "child_components#173": owned([thru]),
        "panels#6213": owned([]), "proxy_in_ports#177": owned([]), "proxy_out_ports#178": owned([]),
        "fft_order#6566": v("Byte", 0), "analysis_fft_order#11047": v("Byte", 11),
        "analysis_fft_fall_speed#11110": v("Byte", 1), "device_revision#13647": v("Byte", REVISION),
        "device_UUID#6369": v("Uuid", uuid), "device_name#6370": v("String", name),
        "description#6371": v("String", description), "creator#6372": v("String", creator),
        "keywords#6374": v("String", tags), "category#6375": v("String", category),
        "has_been_modified#6376": v("Bool", True), "accent_color#9796": v("Byte", 0),
        "sort_order#10243": v("Byte", SORT_ORDER),
    })
    ids = object_ids(body)
    children = body["fields"]["child_components#173"]["value"]
    children.extend({"ObjectRef": ids[id(atom)]} for atom in [*jacks, stereo, stretch, blur_time, feeder])
    trace = nitro_atom(payloads[1], profile, 444, [connection(ids[id(feeder)], 1),
                                                 connected(persistence, DEFAULT_PERSISTENCE)])
    children.append({"Object": trace})
    phosphor = nitro_atom(payloads[2], profile, 504, [connection(ids[id(feeder)], 2)])
    children.append({"Object": phosphor})
    ids = object_ids(body)
    children.append({"ObjectRef": ids[id(persistence)]})
    layers = (
        (phosphor, shaders[1], "VECTORSCOPE_PHOSPHOR_0", 504),
        (trace, shaders[0], "VECTORSCOPE_DISPLAY", 444),
    )
    drawings = []
    for core, shader, identifier, y in layers:
        links = [connection(ids[id(core)], i) for i in range(3)] + [connection() for _ in range(6)]
        drawing = obj(5512, "", {
            "settings#6194": settings(190, y, links),
            "channel_count#607": v("Byte", 0), "name#374": v("String", ""),
            "prevent_parent_from_sleeping#11002": v("Bool", False),
            "preset_identifier#701": v("String", identifier), "#16316": v("WideString", shader),
        })
        drawings.append(drawing)
        children.append({"Object": drawing})
    ids = object_ids(body)
    inspector = inspector_panel(ids, persistence, stereo, blur_time, stretch, help_text)
    body["fields"]["panels#6213"] = owned([main_panel(name, ids, [*jacks, thru], drawings, help_text), inspector])
    body["fields"]["inspector_panel#9820"] = v("ObjectRef", object_ids(body)[id(inspector)])

    build_id = hashlib.sha1(uuid.encode() + bytes([SORT_ORDER, REVISION]) + b"".join(payloads)
                            + b"".join(shader.encode() for shader in shaders)
                            + json.dumps(help_text, sort_keys=True).encode()).hexdigest()
    metadata = {key: v("String", val) for key, val in (
        ("application_version_name", profile["version"]), ("branch", ""), ("comment", ""),
        ("creator", creator), ("device_category", category), ("device_description", description),
        ("device_id", f"module:{uuid}"), ("device_name", name), ("revision_id", build_id),
        ("tags", tags), ("type", "application/bitwig-module"))}
    metadata.update(device_uuid=v("Uuid", uuid), revision_no=v("Int32", REVISION), sort_order=v("Byte", SORT_ORDER))
    return {
        "header": {"format_version": 3, "serialization_format": 2, "document_version": 202,
                   "object_offset": 0, "resources_offset": 0, "flags": 0},
        "metadata": {"class_id": 4, "class_name": "meta", "wide_names": [False] * len(metadata),
                     "fields": metadata},
        "body": body, "meta_nonce": "0" * 32, "body_nonce": "0" * 32,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = project_contracts.load(HERE / "bitwig-project.json")
    inputs, profile = compiler.validate_inputs(args.compiler_inputs)
    compiler.require_target(profile, project["target"])
    codec, _ = compiler.document_parser(inputs, profile)
    target = (args.output or HERE / project["output"]["path"]).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    shaders = [(HERE / shader).read_text(encoding="utf-8") for shader in project["sources"]["sksl"]]
    help_source = HERE / project["sources"]["help"]
    help_text = project_contracts.help_strings(help_source)
    with tempfile.TemporaryDirectory(prefix="vectorscope-", dir=target.parent) as temporary:
        stage = Path(temporary)
        payloads = []
        for source in project["sources"]["nitro"]:
            ast = stage / Path(source).with_suffix(".nitrobin")
            compiler.compile_source(HERE / source, ast, args.compiler_inputs)
            payloads.append(ast.read_bytes())
        description = stage / "module.json"
        description.write_text(json.dumps(document(project, payloads, shaders, profile, help_text)), encoding="utf-8")
        candidate = stage / target.name
        graph.run([str(codec), "from-json", str(description), str(candidate)])
        project_contracts.write_help_resource(target, stage, help_source)
        os.replace(candidate, target)


if __name__ == "__main__":
    main()
