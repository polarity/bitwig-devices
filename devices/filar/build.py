"""Build FILAR or its native voice integration probe from original sources."""

from __future__ import annotations

import argparse
import copy
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from devices.common import document_graph as graph, source_shell
from devices.normalizer.current_format import component_settings, drawing_atom, surface_item, theme_atom
from devices.shard.build_hybrid import compiled_ports, configure_decimal, expression, label, lab as panel, slider, trigger_panel_item
from scripts import compiler_profiles as compiler
from . import init_preset, panel_layout as layout, spectrum


HERE = Path(__file__).resolve().parent
obj, v = source_shell.obj, source_shell.v
field = panel.field
NOTE_EVENT_LAYOUT = "{i32, i32, i32, float, i32, i32, i32, [ 16 x i8 ]}"


def polyphonic(atom: dict, enabled: bool = True) -> None:
    field(atom["fields"]["settings#6194"]["value"], "is_polyphonic#615", enabled)


def host_atom(class_id: int, *, per_voice: bool, channels: int = 0) -> dict:
    atom = obj(class_id, "", {
        "settings#6194": v("Object", component_settings()),
        "channel_count#607": v("Byte", channels),
        "oversampling#608": v("Byte", 0),
    })
    polyphonic(atom, per_voice)
    return atom


def configure_core(core: dict, binary: bytes, *, per_voice: bool) -> None:
    _, ports = compiled_ports(binary)
    for output, specifications in ((False, ports[True]), (True, ports[False])):
        descriptors = []
        for spec in specifications:
            is_event = spec["kind#8561"] == 2
            is_note = is_event and not spec["event_type#8566"]
            channels = 0 if is_note else spec["channel_count#8559"]
            descriptor = source_shell.nitro_port(kind=spec["kind#8561"], channels=channels,
                                                output=output, name=spec["name#8557"])
            field(descriptor, "index#8560", spec["index#8560"])
            if is_note:
                if output or spec["name#8557"] != "note_in":
                    raise ValueError("Unexpected native NoteEvent port")
                field(descriptor, "event_size#8565", 44)
                field(descriptor, "event_type#8566", NOTE_EVENT_LAYOUT)
            elif is_event:
                field(descriptor, "event_size#8565", spec["event_size#8565"])
                field(descriptor, "event_type#8566", spec["event_type#8566"])
            descriptors.append({"Object": descriptor})
        field(core, "nitro_outputs#15757" if output else "nitro_inputs#15756", descriptors)
    field(core, "code_storage#10421", list(b"\0" + binary))
    polyphonic(core, per_voice)


def assemble_document(project: dict, binaries: dict[str, bytes]) -> dict:
    probe = "voice_probe.nitro" in binaries
    document = source_shell.instrument()
    body = document["body"]
    objects = list(graph.iter_owned_objects(body))
    templates = {cid: next(item for item in objects if item["class_id"] == cid)
                 for cid in (289, 1687, 1721)}
    core = copy.deepcopy(templates[1721])
    configure_core(core, binaries["voice_probe.nitro" if probe else "filar.nitro"], per_voice=True)

    note_input = body["fields"]["proxy_in_ports#177"]["value"][1]["Object"]
    output = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    note_relay = host_atom(1435, per_voice=False)
    voice_router = host_atom(350, per_voice=True)
    field(voice_router, "note_priority#16599", 0, "Byte")
    lifetime = host_atom(313, per_voice=True, channels=3)
    field(lifetime, "gate_is_audio#7235", True, "Bool")
    voice_sum = host_atom(303, per_voice=False)
    field(voice_sum, "constant_value#750", 1.0, "Double")

    bindings: list[tuple[dict, dict]] = []

    def bind(entry: dict, target: dict) -> None:
        entry.clear()
        entry.update(v("ObjectRef", 0))
        bindings.append((entry, target))

    def wire(atom: dict, *sources: tuple[dict, int]) -> None:
        entries = []
        for source, port in sources:
            entry = panel.connection(port=port)
            bind(entry["Object"]["fields"]["source_component#248"], source)
            entries.append(entry)
        panel.connections(atom, entries)

    def draw(shader: str, rectangle: tuple[int, int, int, int],
             sources: tuple[tuple[dict, int], ...], suffix: str = "", *, keep_awake: bool = False) -> dict:
        drawing = drawing_atom(shader)
        field(drawing, "prevent_parent_from_sleeping#11002", keep_awake)
        # Bitwig restores shader source by preset key. Tie the key to the source.
        revision = sha256(shader.encode("utf-8")).hexdigest()[:16].upper()
        field(drawing, "preset_identifier#701", f"PANEL_DRAWING_{revision}{suffix}")
        wire(drawing, *sources)
        settings = drawing["fields"]["settings#6194"]["value"]
        settings["fields"]["inport_connections#614"]["value"].extend(
            panel.connection() for _ in range(9 - len(sources)))
        children.append(drawing)
        surface = surface_item(0, panel.grid_layout(*rectangle))
        bind(surface["fields"]["data_model#6220"], drawing)
        return surface

    def decimal(spec: layout.Control, *, per_voice: bool) -> dict:
        control = copy.deepcopy(templates[289])
        configure_decimal(control, spec.name, spec.identifier, spec.minimum, spec.maximum, spec.default,
                          domain=spec.domain, unit=spec.unit, origin=spec.origin, step=-1.0)
        polyphonic(control, per_voice)
        return control

    def knob(control: dict, tooltip: str, x: int, y: int, width: int, height: int, size: int) -> dict:
        item = copy.deepcopy(templates[1687])
        bind(item["fields"]["data_model#6220"], control)
        field(item, "title#6241", "")
        field(item, "tooltip_text#6867", tooltip)
        field(item, "knob_size#6223", size)
        panel.layout(item, x, y, width, height)
        return item

    def small_label(text: str, x: int, y: int, width: int, color: int = 8) -> dict:
        item = label(text, x, y, width, color=color, height=3)
        field(item, "font#7188", 3, "Byte")
        return item

    partial_count = 2 if probe else layout.PARTIALS
    level_specs = [layout.partial_control(index, "Level") for index in range(1, partial_count + 1)]
    levels = [decimal(spec, per_voice=True) for spec in level_specs]
    # Keep the accepted probe's exact value presentation and document hash.
    if probe:
        for control in levels:
            field(control["fields"]["value_type#702"]["value"], "unit#296", 0)
    children = [note_relay, voice_router]
    expressions = []
    if probe:
        width = 48
        height = 53
        items = [label("FILAR · VOICE PROBE", 0, 4, width, height=5)]
        for index, control in enumerate(levels):
            name = level_specs[index].name
            x = 8 + 20 * index
            items.extend((knob(control, name, x, 14, 12, 12, 3), label(name, x, 28, 12)))
        children.extend(levels)
        audio_sources = levels
    else:
        width, height = layout.WIDTH, layout.HEIGHT
        bank_specs = [level_specs, *([layout.partial_control(index, tab) for index in range(1, partial_count + 1)]
                                    for tab in layout.FADER_TABS[1:])]
        banks = [levels, *([decimal(spec, per_voice=True) for spec in specs] for specs in bank_specs[1:])]
        globals_ = {spec.identifier: decimal(spec, per_voice=False) for spec in layout.GLOBALS}
        view = theme_atom([{"id": index, "name": tab} for index, tab in enumerate(layout.FADER_TABS)])
        for name, value in (("name#374", "View"), ("short_name#821", "View"), ("preset_identifier#701", "VIEW")):
            field(view, name, value)
        trigger = host_atom(239, per_voice=False)
        for key, value in (("preset_identifier#701", "DICE"), ("name#374", "Dice"), ("short_name#821", "Dice")):
            field(trigger, key, value, "String")
        counter = copy.deepcopy(templates[1721])
        configure_core(counter, binaries["dice_counter.nitro"], per_voice=False)
        wire(counter, (trigger, 0))
        dice = copy.deepcopy(templates[1721])
        configure_core(dice, binaries["dice.nitro"], per_voice=False)
        wire(dice, (view, 0), (counter, 0))
        for port, control in enumerate(control for bank in banks for control in bank[1:]):
            control["class_id"] = 2037
            control["class_name"] = "settable_decimal_value_atom"
            wire(control, (dice, port))
        children.extend((view, trigger, counter, dice, *(control for bank in banks for control in bank),
                         *globals_.values()))
        packs = []
        for controls, lanes in zip(banks, (4, 4, 8), strict=True):
            for offset in range(0, partial_count, lanes):
                pack = copy.deepcopy(templates[1721])
                configure_core(pack, binaries[f"pack{lanes}.nitro"], per_voice=True)
                wire(pack, *((atom, 0) for atom in controls[offset:offset + lanes]))
                packs.append(pack)
        audio_sources = [*packs, *globals_.values()]
        children.extend(packs)

        display = copy.deepcopy(templates[1721])
        configure_core(display, binaries["display.nitro"], per_voice=False)
        wire(display, (globals_["SPREAD"], 0), (globals_["BEND"], 0), (globals_["TAIL"], 0), (view, 0))
        shader = (HERE / project["sources"]["sksl"][0]).read_text(encoding="utf-8")
        children.append(display)
        # Keep the global panel event path available for Dice between notes.
        surface = draw(shader, (0, 0, width, height), ((display, 0),), keep_awake=True)
        tabs = obj(1712, "button_group_chooser_panel_item", {
            "layout_settings#6226": v("Object", panel.grid_layout(84, 2, 30, 6)),
            "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
            "tooltip_text#6867": v("String", "Switch between partial level, decay and attack"),
            "help_id#10543": v("String", ""), "help_location#10546": v("Byte", 0),
            "data_model#6220": v("ObjectRef", 0), "attribute_id#11012": v("Int16", 457),
            "is_horizontal#6255": v("Bool", True), "break_count#6256": v("Byte", 0),
            "label_style#6257": v("Byte", 0), "button_style#7548": v("Byte", 0),
            "color#10143": v("Int16", 0),
        })
        bind(tabs["fields"]["data_model#6220"], view)
        dice_button = trigger_panel_item(trigger, bindings)
        panel.layout(dice_button, *layout.DICE)
        field(dice_button, "title#6241", "")
        field(dice_button, "tooltip_text#6867", layout.DICE_TOOLTIP)
        dice_icon = obj(1719, "image_panel_item", {
            "layout_settings#6226": v("Object", panel.grid_layout(*layout.DICE)),
            "is_visible#6309": v("Bool", True),
            "svg_data#6259": v("String", layout.DICE_ICON_SVG),
            "horizontal_alignment#6400": v("Byte", 1), "vertical_alignment#6401": v("Byte", 1),
            "scale#6767": v("Double", 1.0), "opacity#6768": v("Double", 1.0),
        })
        items = [surface, label("F I L A R", 4, 2, 22, height=6),
                 label("ADDITIVE / 64 PARTIALS", 28, 2, 40, color=6, height=6), dice_button, dice_icon, tabs]
        items.append(spectrum.build(bindings, expressions))
        for _, text, x, label_width, color in layout.SPECTRUM_LEGEND:
            items.append(small_label(text, x, 9, label_width, color))
        for octave, text in layout.SPECTRUM_TICKS:
            items.append(small_label(text, layout.spectrum_tick_x(octave), 21, 14))
        for mode, (models, specs) in enumerate(zip(banks, bank_specs, strict=True)):
            for index, (control, spec) in enumerate(zip(models, specs), 1):
                fader = slider(layout.partial_x(index), 3, control, bindings)
                panel.layout(fader, layout.partial_x(index), layout.FADER_Y, 3, layout.FADER_HEIGHT)
                field(fader, "tooltip_text#6867", spec.tooltip)
                field(fader, "color#7525", (999, 6, 11)[mode])
                items.append(fader)
                expressions.append(expression(f"VIEW=={mode}", fader, bindings))
        for index in (1, 8, 9, 16, 17, 24, 25, 32):
            items.append(small_label(f"{index:02}", layout.partial_x(index) - 1, layout.SCALE_Y, 5))
        for index, spec in enumerate(layout.GLOBALS):
            x = layout.global_x(index)
            items.append(knob(globals_[spec.identifier], spec.tooltip, x, layout.KNOB_Y,
                              layout.KNOB_WIDTH, layout.KNOB_HEIGHT, 1))
            color = 11 if spec.identifier == "TAIL" else 6
            items.append(small_label(layout.control_label(spec), x, layout.LABEL_Y, layout.KNOB_WIDTH, color))

    wire(note_relay, (note_input, 0))
    wire(voice_router, (note_relay, 0))
    wire(core, (voice_router, 8), *((control, 0) for control in audio_sources))
    wire(lifetime, (core, 0), (core, 1))
    wire(voice_sum, (lifetime, 0))
    wire(output, (voice_sum, 0))
    children.extend((core, lifetime, voice_sum))
    if not probe:
        analysis = copy.deepcopy(templates[1721])
        configure_core(analysis, binaries["sonogram.nitro"], per_voice=False)
        wire(analysis, (voice_sum, 0))
        children.append(analysis)
        splitters = []
        for output_port in range(2):
            splitter = copy.deepcopy(templates[1721])
            configure_core(splitter, binaries["sonogram_split.nitro"], per_voice=False)
            wire(splitter, (analysis, output_port))
            splitters.append(splitter)
        children.extend(splitters)
        tile_shader = (HERE / "sonogram.sksl").read_text(encoding="utf-8")
        tiles = []
        x, y, chart_width, chart_height = layout.SPECTRUM
        tile_width = chart_width // layout.SONOGRAM_TILES
        for tile in range(layout.SONOGRAM_TILES):
            history = copy.deepcopy(templates[1721])
            configure_core(history, binaries["sonogram_history.nitro"], per_voice=False)
            wire(history, (splitters[tile // 3], tile % 3))
            children.append(history)
            rectangle = (x + tile * tile_width, y, tile_width, chart_height)
            tiles.append(draw(tile_shader, rectangle, ((history, 0), (history, 1)), f"_SONOGRAM_{tile}"))
        items[1:1] = tiles
        # Let blank rows leave the display before the native idle timeout.
        field(body, "sleep_level_timeout#1978", 0.55)
    field(body, "child_components#173", [{"Object": item} for item in children])

    device_panel = body["fields"]["panels#6213"]["value"][0]["Object"]
    grid = device_panel["fields"]["root_item#6212"]["value"]
    field(grid, "items#6221", [{"Object": item} for item in items])
    field(device_panel, "width#6232", width)
    field(device_panel, "height#6233", height)
    field(device_panel, "expressions#6277", [{"Object": item} for item in expressions], "ObjectList")
    for name in ("inspector_panel#9820", "context_menu_panel#6834", "header_area_panel#6417",
                 "maximized_panel#7549", "synth_display_panel#10713", "synth_overview_panel#10727",
                 "mixer_eq_panel#10992"):
        field(body, name, None, "NullObject")
    field(body, "device_UUID#385", project["identity"]["uuid"])
    field(body, "device_name#386", project["name"])
    field(body, "category#390", "Synth")
    description = "Native polyphonic modulation integration probe" if probe else "Polyphonic additive synthesizer"
    field(body, "description#2057", description)
    metadata = document["metadata"]
    for name in ("device_name", "preset_name"):
        field(metadata, name, project["name"])
    for name in ("device_id", "device_uuid"):
        field(metadata, name, project["identity"]["uuid"])
    field(metadata, "device_category", "Synth")
    field(metadata, "device_description", body["fields"]["description#2057"]["value"])

    ids = {id(item): index for index, item in enumerate(graph.iter_owned_objects(body), 1)}
    for entry, target in bindings:
        entry["value"] = ids[id(target)]
    return document


def build(output: Path, compiler_inputs: Path, project_file: Path) -> None:
    project = json.loads(project_file.read_text(encoding="utf-8"))
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    compiler.require_target(profile, project["target"])
    parser, _ = compiler.document_parser(inputs, profile)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Compiled ASTs and JSON projections are intermediate: keep them in a
    # temporary folder so only the device and its Init preset remain.
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=output.parent) as staging:
        scratch = Path(staging) / output.name
        binaries = {}
        for source in project["sources"]["nitro"]:
            binary = scratch.with_suffix(f".{Path(source).stem}.nitrobin")
            compiler.compile_source(HERE / source, binary, compiler_inputs)
            binaries[source] = binary.read_bytes()
        document = assemble_document(project, binaries)
        source_json = scratch.with_suffix(".json")
        source_json.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        graph.run([str(parser), "from-json", str(source_json), str(output)])
        graph.run([str(parser), "roundtrip", str(output)])
        if "filar.nitro" in binaries:
            init_json = scratch.with_suffix(".init.json")
            preset = output.with_suffix(".bwpreset")
            init_json.write_text(json.dumps(init_preset.document(project, document)), encoding="utf-8")
            graph.run([str(parser), "from-json", str(init_json), str(preset)])
            graph.run([str(parser), "roundtrip", str(preset)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--project-file", type=Path, default=HERE / "bitwig-project.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = json.loads(args.project_file.read_text(encoding="utf-8"))
    output = args.output or HERE / project["output"]["path"]
    build(output, args.compiler_inputs, args.project_file)


if __name__ == "__main__":
    main()
