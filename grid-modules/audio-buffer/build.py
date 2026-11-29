#!/usr/bin/env python3
"""Build an original Audio Buffer Grid module or its stereo loader probe."""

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
    GRID_INSPECTOR_WIDTH, SIGNAL_COLOR, Jack, connected, control, jack_atom, owned, panel_item, settings,
)
from devices.common.hybrid_controls import compiled_ports, make_port  # noqa: E402
from devices.common.panel_helpers import connection, obj, value as v  # noqa: E402
from devices.common.source_shell import nitro_port  # noqa: E402


MODULE_TYPE = "application/bitwig-module"
PROBE_NAME = "Audio Buffer Stereo Probe"
PROBE_UUID = "09293e2f-0286-49e3-9697-6a981b28f280"
SORT_ORDER = 8
PHASE_PITCH_LOCK = "Keep Pitch"
CAPTURE_ONE_CYCLE = "Capture One Cycle"


INPUT = Jack("IN", "Audio In")
JACKS = (INPUT, Jack("REC", "Record", 2), Jack("PLAY", "Play", 2),
         Jack("RATE", "Rate", default=1.0), Jack("PHASE", "Phase", default=-16777216.0))


def make_panel(ids, inputs, output, controls, jacks, name, drawing=None):
    items = []
    # Grid units have a one-unit gutter between 18-unit cells.
    width, height = (29, 17) if not controls else (71, 35)

    if drawing is not None:
        # Paint the panel art beneath the native controls and ports.
        items.append(panel_item(5517, "", (0, 0, width, height), {
            "data_model#6220": v("ObjectRef", ids[id(drawing)]),
        }))

    def label(text, rect, color=6):
        return panel_item(1683, "label_panel_item", rect, {
            "text#6219": v("String", text), "color#6520": v("Int16", color),
            "horizontal_alignment#6400": v("Byte", 1), "vertical_alignment#6401": v("Byte", 1),
        })

    def port(atom, jack, x):
        items.append(panel_item(2001, "port_panel_item", (x, 5, 5, 5), {
            "data_model#6220": v("ObjectRef", ids[id(atom)]), "attribute_id#11012": v("Byte", 255),
            "title#6241": v("String", ""), "tooltip_text#6867": v("String", jack.name),
            "related_attenuator#10547": v("NullObject"),
        }))

    for index, (atom, jack) in enumerate(zip(inputs, jacks, strict=True)):
        port(atom, jack, 3 + 12 * index)
        if controls:
            items.append(label("In" if index == 0 else jack.name, (12 * index, 10, 11, 4)))
    port(output, Jack("OUT", "Audio Out"), width - 8)
    if controls:
        items.append(label(name, (1, 0, width - 2, 5), SIGNAL_COLOR))
        items.append(label("Out", (width - 11, 10, 11, 4)))
        for index, (atom, title) in enumerate(zip(controls[:2], ("Start", "End"), strict=True)):
            x = 2 + 12 * index
            items.append(panel_item(1687, "knob_panel_item", (x, 15, 11, 11), {
                "data_model#6220": v("ObjectRef", ids[id(atom)]), "attribute_id#11012": v("Byte", 255),
                "title#6241": v("String", title), "knob_size#6223": v("Byte", 1),
                "knob_style#7055": v("Byte", 3),  # Darkest body with a light pointer.
                "show_value_popup#10569": v("Bool", True),
            }))
        items.append(panel_item(1702, "toggle_button_panel_item", (3, 28, 20, 5), {
            "data_model#6220": v("ObjectRef", ids[id(controls[2])]), "attribute_id#11012": v("Byte", 255),
            "title#6241": v("String", "Loop"), "style#6240": v("Byte", 0),  # Raised button.
            "label_style#6267": v("Byte", 0), "color#7527": v("Int16", SIGNAL_COLOR),
        }))
    root = obj(1681, "grid_panel_item", {
        "items#6221": owned(items), "border_style#6228": v("Byte", 1),
        **({"brightness#6245": v("Byte", 0)} if controls else {}),
        "title#6242": v("String", name), "show_title#6243": v("Bool", not controls),
        "title_color#6522": v("Int16", SIGNAL_COLOR),
    })
    return obj(1680, "panel", {
        "name#6211": v("String", "Main"), "root_item#6212": v("Object", root),
        "width#6232": v("Byte", width), "height#6233": v("Byte", height), "expressions#6277": owned([]),
    })


def make_inspector(pitch_lock_id, cycle_capture_id):
    items = [
        panel_item(1702, "toggle_button_panel_item", (2, y, GRID_INSPECTOR_WIDTH - 4, 7), {
            "data_model#6220": v("ObjectRef", control_id), "attribute_id#11012": v("Byte", 255),
            "title#6241": v("String", caption), "style#6240": v("Byte", 4),
            "label_style#6267": v("Byte", 0), "color#7527": v("Int16", SIGNAL_COLOR),
            "tooltip_text#6867": v("String", tooltip),
        })
        for y, control_id, caption, tooltip in (
            (1, pitch_lock_id, PHASE_PITCH_LOCK, "Adjust playback phase to preserve pitch when resizing the region."),
            (9, cycle_capture_id, CAPTURE_ONE_CYCLE, "Record stereo audio between the next two phase wraps."),
        )
    ]
    return obj(1680, "panel", {
        "name#6211": v("String", "Inspector"),
        "root_item#6212": v("Object", obj(1681, "grid_panel_item", {
            "items#6221": owned(items), "border_style#6228": v("Byte", 0),
            "show_title#6243": v("Bool", False),
        })),
        "width#6232": v("Byte", GRID_INSPECTOR_WIDTH), "height#6233": v("Byte", 17),
        "expressions#6277": owned([]),
    })


def nitro_atom(payload, profile, x, y, links, *, polyphonic=True):
    _, ports = compiled_ports(compiler.unpack_ast(payload, profile), grid_abi=True)
    return obj(1721, "nitro_atom", {
        "settings#6194": settings(x, y, links, polyphonic=polyphonic),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "code_path#11357": v("String", ""), "code_storage#10421": v("ByteArray", [0, *payload]),
        "is_code_storage_binary_ast#14616": v("Bool", True), "use_code_path#11360": v("Bool", False),
        "fft_order#6567": v("Byte", 0), "nitro_properties#9972": owned([]),
        **{key: v("ObjectList", [make_port(nitro_port(kind=1, channels=1, output=not direction), spec)
                                 for spec in ports[direction]])
           for direction, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757"))},
    })


def document(project, payloads, profile, *, probe=False):
    name = PROBE_NAME if probe else project["name"]
    identity = project["identity"]
    uuid = PROBE_UUID if probe else identity["uuid"]
    description = "Passes stereo audio through a native Grid module." if probe else project["presentation"]["description"]
    jacks = (INPUT,) if probe else JACKS
    inputs = [jack_atom(jack, 36 + index * 76, 84) for index, jack in enumerate(jacks)]
    controls = [] if probe else [
        control("START", "Loop Start", 36, 0.0), control("END", "Loop End", 112, 1.0),
        control("LOOP", "Loop", 188, False),
        control("PHASE_PITCH_LOCK", PHASE_PITCH_LOCK, 264, False),
        control("CAPTURE_ONE_CYCLE", CAPTURE_ONE_CYCLE, 340, False),
    ]
    shader = "" if probe else (HERE / project["sources"]["sksl"][0]).read_text(encoding="utf-8")
    links = [connected(atom, jack.default) for atom, jack in zip(inputs, jacks, strict=True)]
    links.extend(connected(atom) for atom in controls)
    core = nitro_atom(payloads[0], profile, 36, 284, links)
    output = jack_atom(Jack("OUT", "Audio Out"), 36, 384, core)
    category, creator = identity["category"], identity["creator"]
    keywords = "record stereo buffer loop phase"
    body = obj(1904, "generic_module", {
        "settings#6194": v("NullObject"), "child_components#173": owned([output]),
        "panels#6213": owned([]), "proxy_in_ports#177": owned([]), "proxy_out_ports#178": owned([]),
        "fft_order#6566": v("Byte", 0), "analysis_fft_order#11047": v("Byte", 11),
        "analysis_fft_fall_speed#11110": v("Byte", 1), "device_revision#13647": v("Byte", 1),
        "device_UUID#6369": v("Uuid", uuid), "device_name#6370": v("String", name),
        "description#6371": v("String", description), "creator#6372": v("String", creator),
        "keywords#6374": v("String", keywords), "category#6375": v("String", category),
        "has_been_modified#6376": v("Bool", True), "accent_color#9796": v("Byte", 0),
        "sort_order#10243": v("Byte", SORT_ORDER),
    })
    ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    children = body["fields"]["child_components#173"]["value"]
    children.extend(
        {"ObjectRef": ids[id(item)]} for item in [*inputs, core, *controls]
    )
    drawing = None
    if shader:
        # Eight lanes keep the waveform packet intact across the Grid voice boundary.
        voice = obj(2077, "last_voice_audio_atom", {
            "settings#6194": settings(190, 284, [connection(ids[id(core)], 1)]),
            "channel_count#607": v("Byte", 6),
        })
        children.append({"Object": voice})
        voice_id = next(index for index, item in enumerate(graph.iter_owned_objects(body), 1) if item is voice)
        display = nitro_atom(payloads[1], profile, 190, 335, [connection(voice_id)], polyphonic=False)
        children.append({"Object": display})
        display_id = next(index for index, item in enumerate(graph.iter_owned_objects(body), 1) if item is display)
        drawing = obj(5512, "", {
            "settings#6194": settings(190, 385, [connection(display_id), connection(display_id, 1)]
                                      + [connection() for _ in range(7)], polyphonic=False),
            "channel_count#607": v("Byte", 0), "name#374": v("String", ""),
            "prevent_parent_from_sleeping#11002": v("Bool", False),
            "preset_identifier#701": v("String", "WAVEFORM_DISPLAY"),
            "#16316": v("WideString", shader),
        })
        children.append({"Object": drawing})
        ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    main = make_panel(ids, inputs, output, controls, jacks, name, drawing)
    body["fields"]["panels#6213"] = owned([main])
    if controls:
        inspector = make_inspector(ids[id(controls[3])], ids[id(controls[4])])
        body["fields"]["panels#6213"] = owned([main, inspector])
        inspector_id = next(index for index, item in enumerate(graph.iter_owned_objects(body), 1)
                            if item is inspector)
        body["fields"]["inspector_panel#9820"] = v("ObjectRef", inspector_id)
    revision = 3 if probe else 15
    revision_data = bytes([SORT_ORDER, revision])
    metadata = {key: v("String", val) for key, val in (
        ("application_version_name", profile["version"]), ("branch", ""), ("comment", ""),
        ("creator", creator), ("device_category", category), ("device_description", description),
        ("device_id", f"module:{uuid}"), ("device_name", name),
        ("revision_id", hashlib.sha1(uuid.encode() + revision_data + b"".join(payloads) + shader.encode()).hexdigest()),
        ("tags", keywords), ("type", MODULE_TYPE))}
    metadata.update(device_uuid=v("Uuid", uuid), revision_no=v("Int32", revision), sort_order=v("Byte", SORT_ORDER))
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
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    project = project_contracts.load(HERE / "bitwig-project.json")
    inputs, profile = compiler.validate_inputs(args.compiler_inputs)
    compiler.require_target(profile, project["target"])
    codec, _ = compiler.document_parser(inputs, profile)
    default_output = f"build/probes/{PROBE_NAME}.bwmodule" if args.probe else project["output"]["path"]
    target = (args.output or HERE / default_output).resolve()
    sources = ["stereo_probe.nitro"] if args.probe else project["sources"]["nitro"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="audio-buffer-", dir=target.parent) as temporary:
        stage = Path(temporary)
        payloads = []
        for source in sources:
            ast = stage / Path(source).with_suffix(".nitrobin").name
            compiler.compile_source(HERE / source, ast, args.compiler_inputs)
            payloads.append(ast.read_bytes())
        description = stage / "module.json"
        description.write_text(json.dumps(document(project, payloads, profile, probe=args.probe)),
                               encoding="utf-8")
        candidate = stage / target.name
        graph.run([str(codec), "from-json", str(description), str(candidate)])
        os.replace(candidate, target)


if __name__ == "__main__":
    main()
