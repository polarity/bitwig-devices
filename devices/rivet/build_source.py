"""Build Rivet with original note priority, DSP, panel and local document tools."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from pathlib import Path
import sys

from bitwig_nitro import decompile_nitrobin, serialize_nitrobin
from devices.common import document_graph as graph, source_shell


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load_builder():
    spec = importlib.util.spec_from_file_location("rivet_source_helpers", HERE / "build.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


b = load_builder()
g, lab, v, obj = b.g, b.lab, b.v, b.obj


def transform(document: dict, binary: bytes, shader: str, *, probe: bool) -> dict:
    d = copy.deepcopy(document)
    body = d["body"]
    old = list(graph.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(old, 1)}
    core = next(item for item in old if item["class_id"] == 1721)
    decimal = next(item for item in old if item["class_id"] == 289)
    choice = next(item for item in old if item["class_id"] == 180)
    drawing = next(item for item in old if item["class_id"] == 5512)
    surface = next(item for item in old if item["class_id"] == 5517)
    knob_template = next(item for item in old if item["class_id"] == 1687)
    popup_template = next(item for item in old if item["class_id"] == 1714)
    label_template = next(item for item in old if item["class_id"] == 1683)
    panel = body["fields"]["panels#6213"]["value"][0]["Object"]
    grid = panel["fields"]["root_item#6212"]["value"]
    proxy_entries = body["fields"]["proxy_in_ports#177"]["value"]
    note_proxy = proxy_entries[1]["Object"]
    output_proxy = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    controls = {spec.name: g.configure_decimal(decimal, spec) for spec in b.DECIMALS}
    controls.update({spec.name: g.configure_choice(choice, spec) for spec in b.CHOICES})
    bindings: list[tuple[dict, dict]] = []

    def bind(wrapper: dict, target: dict) -> None:
        wrapper.clear()
        wrapper.update(v("ObjectRef", 0))
        bindings.append((wrapper, target))

    def connection(target: dict | None = None, output: int = 0) -> dict:
        entry = lab.connection(None)
        entry["Object"]["fields"]["outport_index#249"]["value"] = output
        if target is not None:
            bind(entry["Object"]["fields"]["source_component#248"], target)
        return entry

    name, ports = g.compiled_ports(binary)
    assert name == "rivet_v1"
    assert [item["name#8557"] for item in ports[True]] == ["note_in", *b.PORT_NAMES]
    assert [item["name#8557"] for item in ports[False]] == ["out_lr"]
    note_port = source_shell.nitro_port(kind=2, channels=1, output=False, name="note_in")
    note_port["fields"]["event_size#8565"]["value"] = 44
    note_port["fields"]["event_type#8566"]["value"] = "NoteEvent"
    audio_port = source_shell.nitro_port(kind=1, channels=1, output=False)
    value_port = source_shell.nitro_port(kind=3, channels=1, output=False)
    input_descriptors = []
    for item in ports[True]:
        template = note_port if item["kind#8561"] == 2 else value_port if item["kind#8561"] == 3 else audio_port
        descriptor = g.make_port(template, item)
        if item["kind#8561"] == 2:
            descriptor["Object"]["fields"]["event_size#8565"]["value"] = 44
            descriptor["Object"]["fields"]["event_type#8566"]["value"] = "NoteEvent"
        input_descriptors.append(descriptor)
    output_port = source_shell.nitro_port(kind=1, channels=2, output=True)
    core["fields"]["nitro_inputs#15756"]["value"] = input_descriptors
    core["fields"]["nitro_outputs#15757"]["value"] = [g.make_port(output_port, ports[False][0])]
    core["fields"]["code_storage#10421"]["value"] = list(b"\0" + binary)
    g.set_existing(core, "is_code_storage_binary_ast#14616", True, "Bool")
    g.set_existing(core, "use_code_path#11360", False, "Bool")
    g.set_existing(core, "code_path#11357", "", "String")
    core_settings = core["fields"]["settings#6194"]["value"]
    g.set_existing(core_settings, "is_polyphonic#615", False, "Bool")
    lab.connections(core, [connection(note_proxy)] + [connection(controls[name]) for name in b.PORT_CONTROL_NAMES])
    lab.connections(output_proxy, [connection(core)])
    g.set_existing(drawing, "#16316", shader, "String")
    g.set_existing(drawing, "preset_identifier#701", "RIVET_DRAWING", "String")
    g.set_existing(drawing, "prevent_parent_from_sleeping#11002", False, "Bool")
    lab.connections(drawing, [connection() for _ in range(9)])
    bind(surface["fields"]["data_model#6220"], drawing)
    lab.layout(surface, 0, 0, b.WIDTH, b.HEIGHT)
    children = body["fields"]["child_components#173"]["value"]
    body["fields"]["child_components#173"]["value"] = [
        children[0],
        *({"Object": control} for control in controls.values()),
        {"Object": core}, {"Object": drawing},
    ]

    def label(text: str, x: int, y: int, width: int) -> dict:
        item = copy.deepcopy(label_template)
        g.set_existing(item, "text#6219", text, "String")
        g.set_existing(item, "color#6520", 6, "Int16")
        g.set_existing(item, "is_visible#6309", True, "Bool")
        lab.layout(item, x, y, width, 3)
        return item

    def knob(name: str, x: int, y: int, width: int, height: int) -> dict:
        item = copy.deepcopy(knob_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        for key, data, kind in (("title#6241", "", "String"), ("tooltip_text#6867", name, "String"),
                                ("help_id#10543", "", "String"), ("knob_size#6223", 1, "Byte"),
                                ("knob_style#7055", 3, "Byte"), ("label_color#7056", 6, "Int16"),
                                ("pie_color#7057", 0, "Byte")):
            g.set_existing(item, key, data, kind)
        lab.layout(item, x, y, width, height)
        return item

    def popup(name: str, x: int, y: int, width: int, height: int) -> dict:
        item = copy.deepcopy(popup_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        for key, data, kind in (("tooltip_text#6867", name, "String"), ("help_id#10543", "", "String"),
                                ("attribute_id#11012", 457, "Int16"), ("label_style#6262", 0, "Byte"),
                                ("style#6266", 0, "Byte"), ("color#7528", 6, "Int16")):
            g.set_existing(item, key, data, kind)
        lab.layout(item, x, y, width, height)
        return item

    def toggle(name: str, x: int, y: int, width: int) -> dict:
        item = obj(1712, "button_group_chooser_panel_item", {
            "layout_settings#6226": v("Object", lab.grid_layout(x, y, width, 4)),
            "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
            "tooltip_text#6867": v("String", name), "help_id#10543": v("String", ""),
            "help_location#10546": v("Byte", 0), "data_model#6220": v("ObjectRef", 0),
            "attribute_id#11012": v("Int16", 457), "is_horizontal#6255": v("Bool", True),
            "break_count#6256": v("Byte", 0), "label_style#6257": v("Byte", 0),
            "button_style#7548": v("Byte", 0), "color#10143": v("Int16", 0),
        })
        bind(item["fields"]["data_model#6220"], controls[name])
        return item

    items = [surface]
    for spec in b.layout.panel_items():
        if spec.kind == "label":
            item = label(spec.text, spec.x, spec.y, spec.width)
        elif spec.kind == "knob":
            item = knob(spec.control, spec.x, spec.y, spec.width, spec.height)
        elif spec.kind == "popup":
            item = popup(spec.control, spec.x, spec.y, spec.width, spec.height)
        else:
            item = toggle(spec.control, spec.x, spec.y, spec.width)
        items.append(item)
    lab.field(grid, "layout_settings#6226", None, "NullObject")
    lab.field(grid, "items#6221", [{"Object": item} for item in items])
    lab.field(grid, "brightness#6245", 0)
    lab.field(panel, "root_item#6212", grid, "Object")
    lab.field(panel, "width#6232", b.WIDTH)
    lab.field(panel, "height#6233", b.HEIGHT)
    lab.field(panel, "name#6211", "Main")
    lab.field(panel, "expressions#6277", [], "ObjectList")
    lab.field(body, "panels#6213", [{"Object": panel}])
    for key in ("inspector_panel#9820", "context_menu_panel#6834", "header_area_panel#6417",
                "maximized_panel#7549", "synth_display_panel#10713", "synth_overview_panel#10727",
                "mixer_eq_panel#10992"):
        body["fields"][key] = v("NullObject")
    g.set_existing(body, "device_type#391", 2, "Byte")
    g.set_existing(body, "suggest_for_note_input#4846", True, "Bool")
    g.set_existing(body, "suggest_for_audio_input#4847", False, "Bool")
    device_name = "Rivet Probe" if probe else b.NAME
    device_uuid = b.PROBE_UUID if probe else b.UUID
    metadata = d["metadata"]["fields"]
    for key in ("device_name", "preset_name"):
        metadata[key] = v("String", device_name)
    for key in ("device_id", "device_uuid"):
        metadata[key]["value"] = device_uuid
    metadata["device_description"] = v("String", "Original monophonic ladder synthesizer")
    metadata["device_category"] = v("String", "Synth")
    metadata["device_type"] = v("String", "note_to_audio")
    metadata["has_audio_input"] = v("Bool", False)
    metadata["has_note_input"] = v("Bool", True)
    for key, data, kind in (("device_UUID#385", device_uuid, "Uuid"),
                            ("device_name#386", device_name, "String"),
                            ("description#2057", "Original monophonic ladder synthesizer", "String"),
                            ("category#390", "Synth", "String")):
        g.set_existing(body, key, data, kind)
    current = list(graph.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(current, 1)}
    mapping = {old_ids[id(item)]: ids[id(item)] for item in current if id(item) in old_ids}
    for item in current:
        graph.update_direct_refs(item, lambda reference: mapping.get(reference, reference))
    for wrapper, target in bindings:
        wrapper["value"] = ids[id(target)]
    return d


def build_candidate(output: Path | None = None, *, compiler_inputs: Path, probe: bool = False) -> dict:
    from scripts import compiler_profiles as compiler

    output = output or HERE / "build/direct"
    output.mkdir(parents=True, exist_ok=True)
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    parser, _ = compiler.document_parser(inputs, profile)
    source = b.PROBE_SOURCE if probe else b.SOURCE
    binary_path = output / ("rivet_probe.nitrobin" if probe else "rivet_v1.nitrobin")
    evidence = compiler.compile_source(source, binary_path, compiler_inputs)
    binary = binary_path.read_bytes()
    assert serialize_nitrobin(decompile_nitrobin(binary)) == binary
    document = transform(source_shell.instrument(), binary, b.shader_source(), probe=probe)
    json_path = output / ("rivet-probe.json" if probe else "rivet.json")
    json_path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    artifact = output / ("Rivet Probe.bwdevice" if probe else "Rivet.bwdevice")
    graph.run([str(parser), "from-json", str(json_path), str(artifact)])
    graph.run([str(parser), "roundtrip", str(artifact)])
    recovered = json.loads(graph.run([str(parser), "to-json", str(artifact)]).stdout)
    assert recovered["body"] == document["body"]
    report = {"artifact": str(artifact), "artifact_sha256": graph.digest_file(artifact),
              "source_sha256": graph.digest_file(source), "compiler_evidence": evidence,
              "target": f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
              "host_verification": "not-live-tested", "voice_logic": "original-note-event-priority"}
    (output / ("probe-manifest.json" if probe else "manifest.json")).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    if args.probe and not args.out:
        args.out = HERE / "build/probe"  # The probe is a second device with its own name and UUID.
    if args.out:
        print(json.dumps(build_candidate(args.out, compiler_inputs=args.compiler_inputs, probe=args.probe), indent=2))
        return
    from devices.common.standard_output import build_to_manifest
    print(json.dumps(build_to_manifest(HERE, build_candidate, args.compiler_inputs), indent=2))


if __name__ == "__main__":
    main()
