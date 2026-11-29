#!/usr/bin/env python3
"""Build an original Key Quantizer document with the exact target compiler."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(HERE)]

import compiler_profiles
import project_contracts
from devices.common import modulator as m
from devices.common.hybrid_controls import compiled_ports, load, make_port

# Several workspaces have a reference.py; never import it by a shared cache key.
catalog = load(HERE / "reference.py", "key_quantizer_scale_reference")
CUSTOM, MAJOR_MASK = catalog.CUSTOM, catalog.MAJOR_MASK
NOTE_NAMES, SCALES = catalog.NOTE_NAMES, catalog.SCALES

v, obj = m.v, m.obj


def choice(identifier: str, name: str, labels: tuple[str, ...], default=0) -> dict:
    return obj(180, "indexed_value_atom", {
        "settings#6194": v("Object", m.settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", identifier),
        "name#374": v("String", name), "short_name#821": v("String", name),
        "should_inherit_name#10561": v("Bool", False),
        "value_type#702": v("Object", obj(155, "indexed_value_type", {
            "items#393": v("ObjectList", [{"Object": obj(258, "indexed_value_item", {
                "id#650": v("Byte", index), "name#651": v("String", label),
                "icon#9823": v("String", ""), "description#9824": v("String", ""),
                "deprecated#10795": v("Bool", False),
            })} for index, label in enumerate(labels)]),
            "default_value#6958": v("Byte", default), "is_periodic#16667": v("Bool", False),
        })),
        "allow_automation#7489": v("Bool", identifier != "VIEW"),
        "allow_modulation#7490": v("Bool", False), "value#457": v("Byte", default),
    })


def note_control(index: int) -> dict:
    default = bool(MAJOR_MASK & (1 << index))
    return obj(87, "boolean_value_atom", {
        "settings#6194": v("Object", m.settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", f"NOTE_{index}"),
        "name#374": v("String", f"Custom degree {index}"),
        "short_name#821": v("String", NOTE_NAMES[index]),
        "should_inherit_name#10561": v("Bool", False),
        "value_type#702": v("Object", obj(198, "boolean_value_type", {
            "icon_name#4755": v("String", ""), "default_value#6957": v("Bool", default),
        })),
        "allow_automation#7489": v("Bool", True), "allow_modulation#7490": v("Bool", False),
        "value#210": v("Bool", default),
    })


def build_document(project: dict, binary: bytes, profile: dict) -> dict:
    document = m.modulator_shell()
    body = document["body"]
    old = list(m.walk(body))
    knob = next(item for item in old if item["class_id"] == 1763)
    source = knob["fields"]["associated_modulation_source#6846"]["value"]
    name = next(item for item in old if item["class_id"] == 1754)
    name["fields"]["value#6391"] = v("String", "KeyQuant")
    name["fields"]["preset_identifier#6387"] = v("String", "KEY_QUANTIZER_LABEL")
    pending = [(source["fields"]["name_panel_value#6842"], name)]

    # A plain signed decimal avoids the Macro atom's switchable polarity
    # transformation. Only the quantized signal feeds the mapping source.
    control = copy.deepcopy(knob)
    control["class_id"], control["class_name"] = 289, "decimal_value_atom"
    cf = control["fields"]
    for key in ("bipolar_panel_value#6411", "name_panel_value#6841", "associated_modulation_source#6846"):
        del cf[key]
    cf.update({"preset_identifier#701": v("String", "INPUT"),
               "name#374": v("String", "Input"), "short_name#821": v("String", "Input")})
    cf["settings#6194"] = v("Object", m.settings(polyphonic=True))
    cf["value_type#702"]["value"]["fields"].update({
        "min#292": v("Double", -1.0), "max#293": v("Double", 1.0),
        "value_origin#3014": v("Byte", 2), "unit#296": v("Byte", 1),
    })
    scale_names = ("Global (Project)",) + tuple(s[0] for s in SCALES[1:])
    controls = {"input": control, "scale": choice("SCALE", "Scale", scale_names),
                "root": choice("ROOT", "Root", NOTE_NAMES)}
    controls.update({f"note{index}": note_control(index) for index in range(12)})
    transport = obj(1839, "transport_component", {
        "settings#6194": v("Object", m.settings()),
        "use_double_precision_beattime#10070": v("Bool", True),
    })
    templates = m.component_templates()
    all_templates = list(m.walk(templates["body"]))
    core = copy.deepcopy(next(item for item in all_templates if item["class_id"] == 1721))
    port = next(item for item in all_templates if item["class_id"] == 2428)
    _, signature = compiled_ports(compiler_profiles.unpack_ast(binary, profile), typed_value_ports=True)
    core["fields"]["code_storage#10421"] = v("ByteArray", list(b"\0" + binary))
    for incoming, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
        core["fields"][key] = v("ObjectList", [make_port(port, entry) for entry in signature[incoming]])
    ports = [entry["name#8557"] for entry in signature[True]]
    wires = [m.connection(transport, pending, 15) if key == "ksig_hash"
             else m.connection(controls[key], pending) for key in ports]
    core["fields"]["settings#6194"]["value"] = m.settings(0, 0, wires, polyphonic=True)
    source["fields"]["settings#6194"]["value"] = m.settings(0, 0, [m.connection(core, pending)], polyphonic=True)
    source["fields"]["name#3639"] = v("String", project["name"])
    source["fields"]["preset_identifier#3640"] = v("String", "KEY_QUANTIZER_SOURCE")

    main = next(item for item in old if item["class_id"] == 1680)
    detail = copy.deepcopy(main)
    panels = {"Main": main, "Detail": detail}
    items = {key: [] for key in panels}
    expressions = {key: [] for key in panels}
    page = "Main"

    def item(cid, cname, model, rect, extras):
        result = m.panel_item(cid, cname, model, pending, extras)
        result["fields"]["layout_settings#6226"] = v("Object", m.layout(*rect))
        items[page].append({"Object": result})
        return result

    def expression(target, attribute, code):
        reference = v("ObjectRef", 0)
        pending.append((reference, target))
        expressions[page].append({"Object": obj(1728, "panel_expression", {
            "expression#6274": v("String", code), "attribute_id#6316": v("Int16", attribute),
            "panel_item#6275": reference,
        })})

    def label(text, rect):
        return item(1683, "label_panel_item", None, rect, {
            "text#6219": v("String", text), "color#6520": v("Byte", 6),
            "horizontal_alignment#6400": v("Byte", 0), "vertical_alignment#6401": v("Byte", 1),
            "font#7188": v("Byte", 0),
        })

    def input_knob(rect):
        return item(1687, "knob_panel_item", control, rect, {
            "attribute_id#11012": v("Byte", 255), "title#6241": v("String", ""),
            "knob_size#6223": v("Byte", 1), "knob_style#7055": v("Byte", 3),
            "label_color#7056": v("Int16", 6), "pie_color#7057": v("Int16", 6),
            "show_value_popup#10569": v("Bool", True), "show_value_popup_above#12359": v("Bool", False),
            "tooltip_text#6867": v("String", "Bipolar input per voice: -100% to +100%. Modulate by 100% around zero."),
        })

    item(1762, "text_field_panel_item", name, (0, 0, 12, 4), {
        "multiline#6402": v("Bool", False), "horizontal_alignment#6684": v("Byte", 0),
        "style#6685": v("Byte", 0),
    })
    item(1717, "mapping_source_panel_item", source, (12, 0, 5, 4), {
        "attribute_id#11012": v("Byte", 255), "title#6241": v("String", ""),
        "filename#6258": v("String", ""),
        "tooltip_text#6867": v("String", "Map by 60 semitones to a frequency parameter centered on C3. Expand for scale settings."),
    })
    label("Input", (3, 4, 11, 3))
    input_knob((4, 8, 9, 8))

    # A real native Detail panel, independently owned in panels and referenced
    # by modulator_contents.detail_panel, gives the host its expansion affordance.
    page = "Detail"
    label("Key Quantizer", (2, 1, 31, 4))
    label("Input", (2, 6, 12, 3))
    input_knob((2, 10, 11, 9))
    label("0% = root", (15, 12, 18, 3))
    label("C3 / 60 st", (15, 16, 18, 3))
    poly = item(1702, "toggle_button_panel_item", None, (23, 6, 10, 5), {
        "data_model#6220": v("NullObject"), "attribute_id#11012": v("Byte", 255),
        "title#6241": v("String", "POLY"), "icon_name#6239": v("String", ""),
        "style#6240": v("Byte", 5), "label_style#6267": v("Byte", 0),
        "invert_value#6552": v("Bool", False), "is_selected#6719": v("Bool", False),
        "color#7527": v("Int16", 6), "font#7530": v("Byte", 0),
        "tooltip_text#6867": v("String", "Process input and output separately for each instrument voice."),
    })
    expression(poly, 6310, "CAN_BE_POLYPHONIC")
    label("Scale source", (2, 20, 31, 3))
    label("Manual root", (2, 31, 17, 3))
    for key, rect in (("scale", (2, 24, 31, 5)), ("root", (21, 30, 12, 5))):
        popup = item(1714, "popup_chooser_panel_item", controls[key], rect, {
            "attribute_id#11012": v("Int16", 457), "title#6241": v("String", ""),
            "label_style#6262": v("Byte", 0), "style#6266": v("Byte", 7), "color#7528": v("Int16", 6),
            "tooltip_text#6867": v("String", "Manual root; the global project key supplies its own root." if key == "root"
                                       else "Global (Project) follows the project key automatically. Choose a preset or Custom for a manual scale."),
        })
        if key == "root":
            popup["fields"]["is_enabled#6310"] = v("Bool", False)
            expression(popup, 6310, "SCALE != 0")
    label("Custom notes", (2, 36, 31, 3))
    for index in range(12):
        column, row = index % 6, index // 6
        toggle = item(1702, "toggle_button_panel_item", controls[f"note{index}"],
                      (2 + column * 5, 39 + row * 5, 5, 5), {
            "attribute_id#11012": v("Byte", 255), "title#6241": v("String", NOTE_NAMES[index]),
            "icon_name#6239": v("String", ""), "style#6240": v("Byte", 0),
            "label_style#6267": v("Byte", 0), "invert_value#6552": v("Bool", False),
            "is_selected#6719": v("Bool", False), "color#7527": v("Int16", 6), "font#7530": v("Byte", 0),
            "is_enabled#6310": v("Bool", False),
            "tooltip_text#6867": v("String", f"Custom scale degree {index}; enable Custom in Scale source to edit. Root transposes the selection."),
        })
        expression(toggle, 6310, f"SCALE == {CUSTOM}")
        labels = [NOTE_NAMES[(index + root) % 12] for root in range(12)]
        code = json.dumps(labels[-1])
        for root in reversed(range(11)):
            code = f"(ROOT == {root} ? {json.dumps(labels[root])} : {code})"
        expression(toggle, 6241, code)
    empty = label("Empty = Chromatic", (2, 49, 31, 3))
    empty["fields"]["is_visible#6309"] = v("Bool", False)
    all_off = " && ".join(f"!NOTE_{index}" for index in range(12))
    expression(empty, 6309, f"SCALE == {CUSTOM} && {all_off}")

    for panel_name, panel in panels.items():
        width, height = (17, 17) if panel_name == "Main" else (35, 53)
        grid = panel["fields"]["root_item#6212"]["value"]
        grid["fields"]["items#6221"] = v("ObjectList", items[panel_name])
        panel["fields"].update({"name#6211": v("String", panel_name), "width#6232": v("Byte", width),
                               "height#6233": v("Byte", height), "expressions#6277": v("ObjectList", expressions[panel_name])})
    body["fields"]["panels#6213"] = v("ObjectList", [{"Object": panel} for panel in panels.values()])
    detail_ref = v("ObjectRef", 0)
    body["fields"]["detail_panel#6695"] = detail_ref
    pending.append((detail_ref, detail))
    body["fields"].update({"can_be_polyphonic#6707": v("Bool", True),
                           "should_be_polyphonic_by_default#6724": v("Bool", True),
                           "device_revision#13647": v("Byte", 3)})
    # Every executable component is owned and scheduled before its consumer.
    children = [name, transport, *controls.values(), core, source]
    body["fields"]["child_components#173"] = v("ObjectList", [{"Object": child} for child in children])
    uid = project["identity"]["uuid"]
    description = project["presentation"]["description"]
    for key, value in (("device_UUID#6369", uid), ("device_name#6370", project["name"]),
                       ("description#6371", description), ("creator#6372", "Polarity"),
                       ("category#6375", "Math"), ("keywords#6374", "key scale quantizer bipolar pitch")):
        body["fields"][key] = v("Uuid" if key == "device_UUID#6369" else "String", value)
    meta = document["metadata"]["fields"]
    for key, value in (("application_version_name", profile["version"]), ("device_name", project["name"]),
                       ("device_uuid", uid), ("device_id", f"modulator:{uid}"),
                       ("device_category", "Math"), ("device_description", description),
                       ("revision_id", hashlib.sha1(f"{uid}:3".encode()).hexdigest()),
                       ("tags", "key scale quantizer bipolar pitch")):
        meta[key] = v("Uuid" if key == "device_uuid" else "String", value)
    meta["revision_no"] = v("Int32", 3)
    meta["is_polyphonic"] = v("Bool", True)
    m.resolve(body, pending)
    return document


def build(output: Path, inputs: Path) -> dict:
    project = project_contracts.load(HERE / "bitwig-project.json")
    config, profile = compiler_profiles.validate_inputs(inputs)
    compiler_profiles.require_target(profile, project["target"])
    parser, _ = compiler_profiles.document_parser(config, profile)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="key-quantizer-", dir=output.parent) as temporary:
        stage = Path(temporary)
        ast = stage / "key_quantizer.nitrobin"
        compiler_profiles.compile_source(HERE / "key_quantizer.nitro", ast, inputs)
        document = build_document(project, ast.read_bytes(), profile)
        source = stage / "document.json"
        source.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        artifact = stage / output.name
        subprocess.run([str(parser), "from-json", str(source), str(artifact)],
                       check=True, capture_output=True)
        subprocess.run([str(parser), "roundtrip", str(artifact)], check=True, capture_output=True)
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        os.replace(artifact, output)
    return {"output": str(output), "outputSha256": digest, "profileId": config["profileId"],
            "hostVerified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    args = parser.parse_args()
    project = project_contracts.load(HERE / "bitwig-project.json")
    output = args.output or HERE / project["output"]["path"]
    print(json.dumps(build(output.resolve(), args.compiler_inputs.resolve())))


if __name__ == "__main__":
    main()
