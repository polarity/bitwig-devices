#!/usr/bin/env python3
"""Build the original Sonogram Grid module."""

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
from devices.common.hybrid_controls import compiled_ports, make_port, nitro_port  # noqa: E402
from devices.common.panel_helpers import connection, grid_layout, obj, value as v  # noqa: E402

WIDTH, HEIGHT = 53, 35
HEADER_HEIGHT = 7
FREQUENCY_TILES = 8
TIME_SECTIONS = 2
SORT_ORDER = 8
REVISION = 12


def box_layout(width, height, *, expand_height, expand_width=True):
    return v("Object", obj(1695, "box_panel_item_layout_settings", {
        "width#6217": v("Byte", width), "height#6218": v("Byte", height),
        "expand_width#7552": v("Bool", expand_width), "expand_height#7553": v("Bool", expand_height),
    }))


def label(text, layout):
    return obj(1683, "label_panel_item", {
        "layout_settings#6226": layout, "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "text#6219": v("String", text), "color#6520": v("Int16", 6),
        "horizontal_alignment#6400": v("Byte", 1), "vertical_alignment#6401": v("Byte", 1),
    })


def binding(ids, model):
    return {"data_model#6220": v("ObjectRef", ids[id(model)]), "attribute_id#11012": v("Byte", 255)}


def main_panel(name, ids, source, thru, drawings, help_text):
    jack_slot_width = 9

    def jack_slot(item, key):
        jack = panel_item(2001, "port_panel_item", (2, 1, 5, 5), binding(ids, item) | {
            "title#6241": v("String", ""), **help_fields(help_text, key, 3),
            "related_attenuator#10547": v("NullObject"),
        })
        return obj(1681, "grid_panel_item", {
            "layout_settings#6226": box_layout(jack_slot_width, HEADER_HEIGHT,
                                               expand_width=False, expand_height=False),
            "items#6221": owned([jack]),
            "border_style#6228": v("Byte", 0), "show_title#6243": v("Bool", False),
        })

    title = label(name, box_layout(WIDTH - 2 * jack_slot_width, HEADER_HEIGHT, expand_height=False))
    header = obj(1679, "box_panel_item", {
        "layout_settings#6226": box_layout(WIDTH, HEADER_HEIGHT, expand_height=False),
        "items#6221": owned([jack_slot(source, "sonogram.stereo_in"), title, jack_slot(thru, "sonogram.stereo_thru")]),
        "is_horizontal#6209": v("Bool", True), "include_gap#9821": v("Bool", False),
        "border_style#6228": v("Byte", 0),
    })
    plot_height = HEIGHT - HEADER_HEIGHT
    layers = []
    # Preserve the shader's source-over order: newer half first, low bands first.
    for drawing in drawings:
        layers.append(obj(5517, "", {
            "layout_settings#6226": v("Object", obj(1803, "stack_panel_item_layout_settings", {
                "width#6217": v("Int16", WIDTH), "height#6218": v("Int16", plot_height),
            })),
            "data_model#6220": v("ObjectRef", ids[id(drawing)]),
            "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        }))
    plot = obj(1802, "stack_panel_item", {
        "layout_settings#6226": box_layout(WIDTH, plot_height, expand_height=True),
        "items#6221": owned(layers), "border_style#6228": v("Byte", 0),
        **help_fields(help_text, "sonogram.display"),
    })
    root = obj(1679, "box_panel_item", {
        "items#6221": owned([header, plot]), "is_horizontal#6209": v("Bool", False),
        "include_gap#9821": v("Bool", False), "border_style#6228": v("Byte", 1),
    })
    return obj(1680, "panel", {
        "name#6211": v("String", "Main"), "root_item#6212": v("Object", root),
        "width#6232": v("Byte", WIDTH), "height#6233": v("Byte", HEIGHT),
        "width_is_resizeable#10404": v("Bool", True), "height_is_resizeable#10405": v("Bool", True),
        "expressions#6277": owned([]),
    })


def inspector_panel(ids, time, resolution, reassignment, help_text):
    items = [
        panel_item(1687, "knob_panel_item", (1, 1, 12, 12), binding(ids, time) | {
            "title#6241": v("String", ""), "knob_size#6223": v("Byte", 1),
            "show_value_popup#10569": v("Bool", True),
            **help_fields(help_text, "sonogram.time_window"),
        }),
        label("Time Window", v("Object", grid_layout(14, 1, GRID_INSPECTOR_WIDTH - 16, 12))),
        panel_item(1702, "toggle_button_panel_item", (2, 16, GRID_INSPECTOR_WIDTH - 4, 7), binding(ids, resolution) | {
            "title#6241": v("String", "High Resolution"), "style#6240": v("Byte", 0),
            "label_style#6267": v("Byte", 0), "color#7527": v("Int16", SIGNAL_COLOR),
            **help_fields(help_text, "sonogram.high_resolution"),
        }),
        panel_item(1702, "toggle_button_panel_item", (2, 25, GRID_INSPECTOR_WIDTH - 4, 7), binding(ids, reassignment) | {
            "title#6241": v("String", "Reassignment"), "style#6240": v("Byte", 0),
            "label_style#6267": v("Byte", 0), "color#7527": v("Int16", SIGNAL_COLOR),
            **help_fields(help_text, "sonogram.reassignment"),
        }),
    ]
    return obj(1680, "panel", {
        "name#6211": v("String", "Inspector"),
        "root_item#6212": v("Object", obj(1681, "grid_panel_item", {
            "items#6221": owned(items), "border_style#6228": v("Byte", 0),
            "show_title#6243": v("Bool", False),
        })),
        "width#6232": v("Byte", GRID_INSPECTOR_WIDTH), "height#6233": v("Byte", 34),
        "expressions#6277": owned([]),
    })


def nitro_atom(payload, profile, placement, links):
    _, signature = compiled_ports(compiler.unpack_ast(payload, profile), grid_abi=True)
    return obj(1721, "nitro_atom", {
        "settings#6194": settings(*placement, links),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "code_path#11357": v("String", ""), "code_storage#10421": v("ByteArray", [0, *payload]),
        "is_code_storage_binary_ast#14616": v("Bool", True), "use_code_path#11360": v("Bool", False),
        "fft_order#6567": v("Byte", 0), "nitro_properties#9972": owned([]),
        **{key: v("ObjectList", [make_port(nitro_port(kind=1, channels=1, output=not direction), spec)
                                 for spec in signature[direction]])
           for direction, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757"))},
    })


def document(project, payloads, shader, profile, help_text):
    identity = project["identity"]
    uuid, name = identity["uuid"], project["name"]
    category, creator = identity["category"], identity["creator"]
    description = project["presentation"]["description"]
    tags = "analysis spectrogram spectrum FFT history display stereo"

    source = jack_atom(Jack("IN", "Stereo In"), 36, 84)
    time = control("TIME_WINDOW", "Time Window", 112, 2.0,
                   minimum=0.75, maximum=6.0, unit=3, smoothing=False)
    resolution = control("HIGH_RESOLUTION", "High Resolution", 188, True)
    reassignment = control("REASSIGNMENT", "Reassignment", 264, False)
    # A changing automation curve would continuously reset the time history.
    for atom in (time, resolution, reassignment):
        atom["fields"]["allow_automation#7489"] = v("Bool", False)
        atom["fields"]["allow_modulation#7490"] = v("Bool", False)

    analysis, history, split, delay, split_pair = payloads
    core = nitro_atom(analysis, profile, (36, 284),
                     [connected(source), connected(time, 2.0), connected(resolution, 1.0), connected(reassignment)])
    thru = jack_atom(Jack("THRU", "Stereo Thru"), 36, 384, core)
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
    ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    children = body["fields"]["child_components#173"]["value"]
    children.extend({"ObjectRef": ids[id(item)]} for item in (source, core, time, resolution, reassignment))

    def schedule(atom):
        children.append({"Object": atom})
        return next(index for index, item in enumerate(graph.iter_owned_objects(body), 1) if item is atom)

    core_id = ids[id(core)]
    section_feeds = [[] for _ in range(TIME_SECTIONS)]
    for bank in range(2):
        feed_id, feed_port = core_id, 1 + bank
        for section in range(TIME_SECTIONS):
            x = 36 + bank * 76
            y = 390 + section * 220
            splitter = schedule(nitro_atom(split, profile, (x, y), [connection(feed_id, feed_port)]))
            for lane in range(FREQUENCY_TILES // 4):
                pair = schedule(nitro_atom(split_pair, profile, (x, y + 40 + lane * 40),
                                           [connection(splitter, lane)]))
                section_feeds[section].extend((pair, port) for port in range(2))
            if section + 1 < TIME_SECTIONS:
                feed_id = schedule(nitro_atom(delay, profile, (x, y + 160), [connection(feed_id, feed_port)]))
                feed_port = 0
    drawings = []
    for index in range(FREQUENCY_TILES * TIME_SECTIONS):
        section, tile = divmod(index, FREQUENCY_TILES)
        splitter, port = section_feeds[section][tile]
        x = 190 + tile * 76
        y = 284 + section * 150
        history_id = schedule(nitro_atom(history, profile, (x, y),
                                         [connection(splitter, port)]))
        links = [connection(history_id, output) for output in range(3)]
        drawing = obj(5512, "", {
            "settings#6194": settings(x, y + 65, links + [connection() for _ in range(6)]),
            "channel_count#607": v("Byte", 0), "name#374": v("String", ""),
            "prevent_parent_from_sleeping#11002": v("Bool", False),
            "preset_identifier#701": v("String", f"SONOGRAM_TILE_{index}"),
            "#16316": v("WideString", f"const float TILE = {tile}.0;\nconst int AGE_SECTION = {section};\n{shader}"),
        })
        drawings.append(drawing)
        children.append({"Object": drawing})
    ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    main = main_panel(name, ids, source, thru, drawings, help_text)
    inspector = inspector_panel(ids, time, resolution, reassignment, help_text)
    body["fields"]["panels#6213"] = owned([main, inspector])
    ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    body["fields"]["inspector_panel#9820"] = v("ObjectRef", ids[id(inspector)])

    build_id = hashlib.sha1(uuid.encode() + bytes([SORT_ORDER, REVISION]) + b"".join(payloads)
                            + shader.encode() + json.dumps(help_text, sort_keys=True).encode()).hexdigest()
    metadata = {key: v("String", value) for key, value in (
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
    shader = (HERE / project["sources"]["sksl"][0]).read_text(encoding="utf-8")
    help_source = HERE / project["sources"]["help"]
    help_text = project_contracts.help_strings(help_source)
    with tempfile.TemporaryDirectory(prefix="sonogram-", dir=target.parent) as temporary:
        stage = Path(temporary)
        payloads = []
        for source in project["sources"]["nitro"]:
            ast = stage / Path(source).with_suffix(".nitrobin")
            compiler.compile_source(HERE / source, ast, args.compiler_inputs)
            payloads.append(ast.read_bytes())
        description = stage / "module.json"
        description.write_text(json.dumps(document(project, payloads, shader, profile, help_text)), encoding="utf-8")
        candidate = stage / target.name
        graph.run([str(codec), "from-json", str(description), str(candidate)])
        project_contracts.write_help_resource(target, stage, help_source)
        os.replace(candidate, target)


if __name__ == "__main__":
    main()
