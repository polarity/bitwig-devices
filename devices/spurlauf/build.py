"""Build the recording-first Spurlauf Audio FX for the pinned Windows compiler."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from devices.common import document_graph as graph, hybrid_controls as controls
from devices.common.nitro_storage import source_fields
from devices.common import panel_helpers as panel, source_shell
from devices.halftime import current_format as audio
from devices.normalizer import current_format as fmt
from scripts import compiler_profiles

v = panel.value
PROJECT = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
WAVE_TILE_COUNT = 16
MAIN_TILE_WIDTH = 4
MAIN_WAVE_X = 10
MAIN_WAVE_END = MAIN_WAVE_X + WAVE_TILE_COUNT * MAIN_TILE_WIDTH
MAIN_DIRECTION_X = MAIN_WAVE_END + 2
MAIN_DIRECTION_WIDTH = 8
MAIN_MIX_X = MAIN_DIRECTION_X + MAIN_DIRECTION_WIDTH + 2
PARAMETERS = (
    ("start", "Start %", 0, 100, (0, 20, 40, 60)),
    ("end", "End %", 0, 100, (100, 80, 90, 100)),
    ("speed", "Speed", -4, 4, (1, 1, 1, 1)),
    ("level", "Level %", 0, 100, (25, 25, 25, 25)),
    ("pitch", "Pitch st", -48, 48, (0, 0, 0, 0)),
    ("stretch", "Stretch", 0, 16, (0, 0, 4, 8)),
    ("grain", "Grain ms", 5, 500, (80, 80, 90, 180)),
)
EXTRA_PARAMETERS = (
    ("pan", "Pan", -100, 100, (0, 0, 0, 0)),
    ("fade", "Fade %", 0, 50, (1, 1, 1, 1)),
    ("direction", "Direction", 0, 2, (0, 0, 0, 0)),
    ("engine", "Engine", 0, 1, (0, 0, 0, 0)),
)


def own(*objects):
    return v("ObjectList", [{"Object": item} for item in objects])


def document(binaries, profile):
    doc = source_shell.audio_effect()
    body = doc["body"]["fields"]
    templates = {o["class_id"]: o for o in graph.iter_owned_objects(doc["body"])}
    bindings = []

    def ref(target):
        wrapper = v("ObjectRef", 0)
        bindings.append((wrapper, target))
        return wrapper

    def link(target, port=0):
        item = panel.connection(port=port)
        item["Object"]["fields"]["source_component#248"] = ref(target)
        return item

    params = {}
    for key, choices in (("MODE", ("Monitor", "Record", "Play")), ("HEAD", tuple("ABCD"))):
        spec = controls.ChoiceSpec(key.title(), key, choices)
        params[key] = controls.configure_choice(templates[180], spec)
    for index, head in enumerate("ABCD"):
        for key, label, lo, hi, defaults in PARAMETERS:
            identifier = f"{head}_{key.upper()}"
            spec = controls.DecimalSpec(f"{head} {label}", identifier, lo, hi, defaults[index], 2)
            params[identifier] = controls.configure_decimal(templates[289], spec)

    for head in "ABCD":
        for key, label, lo, hi, defaults in EXTRA_PARAMETERS:
            identifier = f"{head}_{key.upper()}"
            if key in ("direction", "engine"):
                params[identifier] = controls.configure_choice(templates[180], controls.ChoiceSpec(
                    f"{head} {label}", identifier, ("Fwd", "Back", "Ping-pong") if key == "direction" else ("Tape", "Grain"), defaults["ABCD".index(head)]))
            else:
                params[identifier] = controls.configure_decimal(templates[289], controls.DecimalSpec(
                    f"{head} {label}", identifier, lo, hi, defaults["ABCD".index(head)], 1))
    for head in "ABCD":
        for key, low, high in (("MOVE", -100, 100), ("DRAG_START", 0, 100), ("DRAG_END", 0, 100)):
            identifier = f"{head}_{key}"
            params[identifier] = controls.configure_decimal(templates[289], controls.DecimalSpec(
                identifier, identifier, low, high, 0, 3))
            params[identifier]["fields"]["allow_automation#7489"] = v("Bool", False)
            params[identifier]["fields"]["allow_modulation#7490"] = v("Bool", False)
    audio_in, notes = audio.proxy(), audio.proxy(note=True)
    compensation = audio.delay_compensation()
    panel.connections(compensation, [link(audio_in)])
    def nitro(filename, wires, expected):
        core = copy.deepcopy(templates[1721])
        _, ports = controls.compiled_ports(compiler_profiles.unpack_ast(binaries[filename], profile), typed_value_ports=True)
        if [p["name#8557"].upper() for p in ports[True]] != expected:
            raise ValueError(f"{filename}: port order differs from the wiring")
        core["fields"].update({
            "settings#6194": v("Object", fmt.component_settings(connections=wires)),
            **source_fields(HERE / filename),
        })
        for incoming, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
            ports_for_direction = []
            for spec in ports[incoming]:
                template = source_shell.nitro_port(kind=spec["kind#8561"], channels=spec["channel_count#8559"], output=not incoming)
                ports_for_direction.append(controls.make_port(template, spec))
            core["fields"][key] = v("ObjectList", ports_for_direction)
        return core

    packed_keys = [f"{h}_{key}" for h in "ABCD" for key in ("PAN", "FADE")]
    mix = nitro("mix_controls.nitro", [link(params[k]) for k in packed_keys], packed_keys)
    regions = [nitro("region_controls.nitro", [link(params[f"{h}_{k}"]) for k in ("START", "END", "MOVE")],
                     ["START", "END", "MOVE"]) for h in "ABCD"]
    keys = [key for key in params if key != "HEAD" and key not in packed_keys and not key.endswith(("_MOVE", "_DRAG_START", "_DRAG_END"))]
    wires = [link(compensation)]
    for key in keys:
        if key.endswith(("_START", "_END")):
            wires.append(link(regions["ABCD".index(key[0])], int(key.endswith("_END"))))
        else:
            wires.append(link(params[key]))
    core = nitro("spurlauf.nitro", [*wires, link(mix)], ["INPUT_LR", *keys, "MIX_CONTROLS"])
    shader = (HERE / "display.sksl").read_text(encoding="utf-8")
    tiles, drawings, addresses = [], [], []
    for tile in range(WAVE_TILE_COUNT):
        address = controls.configure_decimal(templates[289], controls.DecimalSpec(
            f"Wave tile {tile}", f"WAVE_TILE_{tile}", 0, 15, tile, 0))
        address["fields"]["allow_automation#7489"] = v("Bool", False)
        address["fields"]["allow_modulation#7490"] = v("Bool", False)
        addresses.append(address)
        receiver = nitro("wave_tile.nitro", [link(core, 2), link(address), link(params["HEAD"])],
                         ["PACKET", "TILE_INDEX", "SELECTED_HEAD"])
        tiles.append(receiver)
        for variant, detail in (("MAIN", "false"), ("EXPANDED", "true")):
            drawing = fmt.drawing_atom(
                f"const bool detail = {detail};\nconst float tileOffset = {tile}.0;\n"
                f"const float compactPlotWidth = {4 * (MAIN_WAVE_END - MAIN_WAVE_X)}.0;\n" + shader)
            drawing["fields"]["preset_identifier#701"] = v("String", f"{variant}_DISPLAY_{tile}")
            panel.connections(drawing, [link(core, 1), link(receiver), link(receiver, 1)] + [panel.connection() for _ in range(6)])
            drawings.append(drawing)
    output = copy.deepcopy(templates[50])
    panel.connections(output, [link(core)])
    def artwork(name, source, signal=None):
        atom = fmt.drawing_atom(source)
        atom["fields"]["preset_identifier#701"] = v("String", name)
        wires = [signal] if signal is not None else []
        panel.connections(atom, wires + [panel.connection() for _ in range(9 - len(wires))])
        return atom

    chrome_source = (HERE / "chrome.sksl").read_text(encoding="utf-8")
    chrome = {
        name: artwork(f"SPURLAUF_{name.upper()}", f"const int part = {index};\n" + chrome_source)
        for index, name in enumerate(("case", "section", "rule", "cassette", "wordmark"))
    }
    button_source = (HERE / "button.sksl").read_text(encoding="utf-8")
    button_palettes = {
        "A": (.529, .725, 1.0), "B": (.957, .714, .478), "C": (.753, .659, 1.0), "D": (.945, .592, .702),
        "Monitor": (.651, .694, .843), "Record": (.957, .714, .478), "Play": (.753, .659, 1.0),
    }
    button_faces = {}
    for caption, accent in button_palettes.items():
        for active in (False, True):
            style = 1 if len(caption) == 1 else 0
            source = (f"const float3 accent = float3{accent};\nconst int style = {style};\nconst int row = 0;\n"
                      f"const bool active = {str(active).lower()};\nconst int arrow = -1;\n")
            button_faces[caption, active] = artwork(f"BUTTON_{caption.upper()}_{int(active)}", source + button_source)
    direction_faces = {}
    for head in "ABCD":
        row = "ABCD".index(head)
        for index in range(3):
            source = (f"const float3 accent = float3{button_palettes[head]};\nconst int style = 2;\n"
                      f"const int row = {row};\nconst bool active = false;\nconst int arrow = {index};\n")
            direction_faces[head, index] = artwork(f"DIRECTION_{head}_{index}", source + button_source)
    quick_keys = ("LEVEL", "PAN", "PITCH")
    quick_ports = [f"{head}_{key}" for key in quick_keys for head in "ABCD"]
    quick = nitro("quick_controls.nitro", [link(params[key]) for key in quick_ports], quick_ports)
    dial_source = (HERE / "dial.sksl").read_text(encoding="utf-8")
    dials = {}
    for port, (key, minimum, span) in enumerate((("LEVEL", 0, 100), ("PAN", -100, 200), ("PITCH", -48, 96))):
        for index, head in enumerate("ABCD"):
            source = (f"const int head = {index};\nconst float minimum = {minimum}.0;\n"
                      f"const float span = {span}.0;\n")
            dials[head, key] = artwork(f"DIAL_{head}_{key}", source + dial_source, link(quick, port))

    def make_panel(expanded):
        width, height = (240, 132) if expanded else (MAIN_MIX_X + 26, 53)
        expressions = []

        def size(w, h, grow_x=False, grow_y=False):
            return panel.obj(1695, "box_panel_item_layout_settings", {
                "width#6217": v("Int16", w), "height#6218": v("Int16", h),
                "expand_width#7552": v("Bool", grow_x), "expand_height#7553": v("Bool", grow_y)})

        def placed(item, layout):
            item["fields"]["layout_settings#6226"] = v("Object", layout)
            return item

        def stack_size(w, h):
            return panel.obj(1803, "stack_panel_item_layout_settings", {
                "width#6217": v("Int16", w), "height#6218": v("Int16", h)})

        def surface(atom, layout):
            item = fmt.surface_item(0, layout)
            item["fields"]["data_model#6220"] = ref(atom)
            return item

        def container(children, layout, *, horizontal=False):
            fields = {"items#6221": own(*children), "layout_settings#6226": v("Object", layout),
                      "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
                      "border_style#6228": v("Byte", 0), "brightness#6245": v("Byte", 0)}
            fields.update({"is_horizontal#6209": v("Bool", horizontal), "include_gap#9821": v("Bool", False),
                           "horizontal_alignment#6210": v("Byte", 0), "vertical_alignment#6225": v("Byte", 0)})
            return panel.obj(1679, "box_panel_item", fields)

        def label(text, layout, align=1):
            item = placed(copy.deepcopy(templates[1683]), layout)
            item["fields"]["text#6219"] = v("String", text)
            item["fields"]["horizontal_alignment#6400"] = v("Byte", align)
            return item

        def click(items, layout, action, description):
            return panel.obj(3405, "clickable_container_panel_item", {
                "layout_settings#6226": v("Object", layout),
                "items#6221": own(*items),
                "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
                "border_style#6228": v("Byte", 0), "brightness#6245": v("Byte", 0),
                "click_action#10185": v("String", action),
                "click_description#11122": v("String", description),
                "doubleclick_action#10186": v("String", "")})

        def painted_button(caption, key, index, layout, w, h):
            faces = []
            for active in (False, True):
                face = surface(button_faces[caption, active], stack_size(w, h))
                expression(face, 6309, f"{key}{'==' if active else '!='}{index}")
                faces.append(face)
            return click([*faces, label(caption, stack_size(w, h))], layout,
                         f"{key}.set_value({index})", f"Select head {caption}" if key == "HEAD" else caption)

        def direction_items(head, layout):
            key = f"{head}_DIRECTION"
            faces = [surface(direction_faces[head, index], copy.deepcopy(layout)) for index in range(3)]
            for index, face in enumerate(faces):
                expression(face, 6309, f"{key}=={index}")
            target = parameter(key, layout, "choice")
            # A plain icon-only trigger reserves no space for a native
            # chevron or caption. The choices themselves retain their names.
            target["fields"]["style#6266"] = v("Byte", 7)
            target["fields"]["label_style#6262"] = v("Byte", 1)
            return [target, *faces]

        def number(key, layout):
            item = fmt.number_item(0, layout)
            item["fields"]["is_enabled#6310"] = v("Bool", True)
            item["fields"]["data_model#6220"] = ref(params[key])
            item["fields"]["tooltip_text#6867"] = v("String", params[key]["fields"]["name#374"]["value"])
            return item

        def dial_target(key, layout):
            return panel.obj(1685, "slider_panel_item", {
                "layout_settings#6226": v("Object", layout),
                "data_model#6220": ref(params[key]),
                "is_visible#6309": v("Bool", True),
                "is_enabled#6310": v("Bool", True),
                "tooltip_text#6867": v("String", params[key]["fields"]["name#374"]["value"]),
                "is_horizontal#6244": v("Bool", False),
                "style#6263": v("Byte", 1),
                "allow_jump#11134": v("Bool", False),
                "show_value_popup#10599": v("Bool", False),
            })

        def parameter(key, layout, kind):
            if kind == "number":
                return number(key, layout)
            item = placed(copy.deepcopy(templates[1714 if kind == "choice" else 1687]), layout)
            item["fields"].update({
                "data_model#6220": ref(params[key]),
                "tooltip_text#6867": v("String", params[key]["fields"]["name#374"]["value"]),
            })
            if kind == "choice":
                item["fields"].update({"attribute_id#11012": v("Int16", 457),
                                       "style#6266": v("Byte", 0), "label_style#6262": v("Byte", 0)})
            else:
                item["fields"].update({"attribute_id#11012": v("Int16", 712),
                                       "title#6241": v("String", ""),
                                       "knob_size#6223": v("Byte", 2)})
            return item

        def selected_controls(key, layout, kind, *, grain_only=False):
            variants = []
            for index, head in enumerate("ABCD"):
                identifier = f"{head}_{key.upper()}"
                item = parameter(identifier, copy.deepcopy(layout), kind)
                if grain_only:
                    item["fields"]["is_enabled#6310"] = v("Bool", False)
                variants.append(item)
                expression(item, 6309, f"HEAD=={index}")
                expression(item, 6310, f"{head}_ENGINE==1" if grain_only else f"HEAD=={index}")
            return variants

        def expression(item, attribute, source):
            expressions.append(panel.obj(1728, "panel_expression", {
                "expression#6274": v("String", source), "panel_item#6275": ref(item),
                "attribute_id#6316": v("Int16", attribute)}))

        def region_plot(head, layout):
            start, end, move = (f"{head}_{key}" for key in ("START", "END", "MOVE"))
            a, b = f"{head}_DRAG_START", f"{head}_DRAG_END"
            delta = f"({move}.value < 0.0 - {a}.value ? 0.0 - {a}.value : ({move}.value > 100.0 - {b}.value ? 100.0 - {b}.value : {move}.value))"
            children = []
            axis_layout = panel.obj(1803, "stack_panel_item_layout_settings", {
                "width#6217": v("Int16", 0), "height#6218": v("Int16", 0)})
            common = {
                "layout_settings#6226": v("Object", axis_layout),
                "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
                "is_interactive#6499": v("Bool", True), "limit_to_display_range#11117": v("Bool", True),
                "color#6518": v("Byte", 6)}
            for key, target, release in (
                ("Start", start, f"{start}.set_value({start}.value < {end}.value - 0.001 ? {start}.value : {end}.value - 0.001)"),
                ("End", end, f"{end}.set_value({end}.value > {start}.value + 0.001 ? {end}.value : {start}.value + 0.001)")):
                line = panel.obj(1807, "display_line_panel_item", {
                    **copy.deepcopy(common), "component#6503": ref(params[target]),
                    "is_horizontal#6498": v("Bool", True), "offset#6497": v("Double", 0),
                    "press_action#10779": v("String", f"HEAD.set_value({"ABCD".index(head)})"),
                    "release_action#10888": v("String", release),
                    "tooltip_text#6867": v("String", f"{head} loop {key.lower()}")})
                children.append(line)
            grip = panel.obj(1806, "display_point_panel_item", {
                **copy.deepcopy(common), "component_x#6512": ref(params[move]), "component_y#6513": v("NullObject"),
                "gain_x#6991": v("Double", 1), "gain_y#6992": v("Double", 1),
                "offset_x#6500": v("Double", 0), "offset_y#6501": v("Double", .5),
                "label#6496": v("String", ""), "point_style#13594": v("Byte", 0),
                "show_modulated_value#6730": v("Bool", False),
                "press_action#10779": v("String", f"{a}.set_value({start}.value); {b}.set_value({end}.value); HEAD.set_value({"ABCD".index(head)})"),
                "release_action#10888": v("String", f"{start}.set_value({a}.value + {delta}); {end}.set_value({b}.value + {delta}); {move}.set_value(0.0)"),
                "tooltip_text#6867": v("String", f"{head} move loop, preserving length")})
            for action in ('press_action#10779', 'release_action#10888'):
                grip['fields'][action]['value'] = '{ ' + grip['fields'][action]['value'] + '; }'
            safe_move = f"({move} < 0.0 - {start} ? 0.0 - {start} : ({move} > 100.0 - {end} ? 100.0 - {end} : {move}))"
            expression(grip, 6500, f"({start} + {end}) * 0.5 + {safe_move} - {move}")
            children.append(grip)
            return panel.obj(1804, "display_panel_item", {
                "layout_settings#6226": v("Object", layout), "items#6221": own(*children),
                "border_style#6228": v("Byte", 0), "brightness#6245": v("Byte", 0),
                "x_min#6504": v("Double", 0), "x_max#6505": v("Double", 100),
                "x_domain#6506": v("Byte", 0), "x_unit#6507": v("Byte", 0),
                "y_min#6508": v("Double", 0), "y_max#6509": v("Double", 1),
                "y_domain#6510": v("Byte", 0), "y_unit#6511": v("Byte", 0),
                **{f"{side}_margin_visible#{fid}": v("Bool", False) for side, fid in
                   zip(("left", "right", "top", "bottom"), range(10289, 10293))}})

        modes = ("Monitor", "Record", "Play")
        captions = {p[0]: p[1] for p in (*PARAMETERS, *EXTRA_PARAMETERS)}

        def spacer(w=0, h=0, *, grow_x=False, grow_y=False):
            return label("", size(w, h, grow_x, grow_y))

        def stack(children, layout):
            return panel.obj(1802, "stack_panel_item", {
                "layout_settings#6226": v("Object", layout), "items#6221": own(*children),
                "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True)})

        def waveform(layout):
            return container([
                surface(drawings[2 * tile + int(expanded)], size(1, 1, True, True))
                for tile in range(WAVE_TILE_COUNT)
            ], layout, horizontal=True)

        result = copy.deepcopy(templates[1680])
        if not expanded:
            # Direct grid tiles enforce the waveform bounds in Bitwig; a
            # growing box inside a stack exceeded the original chart width.
            xy = panel.grid_layout
            fixed = [
                surface(chrome["case"], xy(0, 0, width, height)),
                surface(chrome["wordmark"], xy(2, 2, 24, 6)),
                surface(chrome["cassette"], xy(2, 10, 8, 7)),
                surface(chrome["rule"], xy(2, 43, width - 4, 1)),
            ]
            for tile in range(WAVE_TILE_COUNT):
                fixed.append(surface(drawings[2 * tile],
                                     xy(MAIN_WAVE_X + tile * MAIN_TILE_WIDTH, 10, MAIN_TILE_WIDTH, 31)))
            for index, caption in enumerate(modes):
                fixed.append(painted_button(caption, "MODE", index,
                                            xy(width - 70 + index * 23, 2, 20, 6), 20, 6))

            columns = (("Dir", MAIN_DIRECTION_X, MAIN_DIRECTION_WIDTH), ("Level", MAIN_MIX_X, 8),
                       ("Pan", MAIN_MIX_X + 8, 8), ("Pitch", MAIN_MIX_X + 16, 8))
            for title, x, w in columns:
                fixed.append(label(title, xy(x, 10, w, 6)))

            for index, head in enumerate("ABCD"):
                y = 18 + 6 * index
                fixed.insert(1, region_plot(head, xy(MAIN_WAVE_X + 1, y, MAIN_WAVE_END - MAIN_WAVE_X - 2, 5)))
                fixed.append(painted_button(head, "HEAD", index, xy(2, y, 8, 5), 8, 5))
                fixed.extend(direction_items(head, xy(MAIN_DIRECTION_X, y, MAIN_DIRECTION_WIDTH, 5)))
                for column, key in enumerate(quick_keys):
                    layout = xy(MAIN_MIX_X + 8 * column, y, 8, 5)
                    fixed.extend((dial_target(f"{head}_{key}", layout),
                                  surface(dials[head, key], copy.deepcopy(layout))))

            for key, title, x, w in (
                ("fade", "Fade %", 3, 12), ("start", "Start %", 15, 12), ("end", "End %", 27, 12),
                ("engine", "Engine", 44, 14), ("speed", "Speed", 61, 14),
                ("stretch", "Stretch", 77, 14), ("grain", "Grain ms", 93, 15),
            ):
                grain_only = key in ("speed", "stretch", "grain")
                caption_bounds = xy(x, 44, w, 3)
                if grain_only:
                    for index, head in enumerate("ABCD"):
                        heading = label(title, copy.deepcopy(caption_bounds))
                        heading["fields"]["is_enabled#6310"] = v("Bool", False)
                        expression(heading, 6309, f"HEAD=={index}")
                        expression(heading, 6310, f"{head}_ENGINE==1")
                        fixed.append(heading)
                else:
                    fixed.append(label(title, caption_bounds))
                fixed.extend(selected_controls(key, xy(x, 47, w, 4), "choice" if key == "engine" else "number",
                                               grain_only=grain_only))
            grid = result["fields"]["root_item#6212"]["value"]
            grid["fields"]["layout_settings#6226"] = v("NullObject")
            grid["fields"]["items#6221"] = own(*fixed)
        else:
            header_cells = [
                spacer(4), surface(chrome["wordmark"], size(28, 8)), spacer(4),
                label("STEREO TAKE / 16 s", size(52, 8), 0), spacer(grow_x=True),
            ]
            for index, caption in enumerate(modes):
                header_cells.extend((painted_button(caption, "MODE", index, size(18, 8), 18, 6), spacer(2)))
            header_cells.append(spacer(13))
            header = container(header_cells, size(0, 8, True), horizontal=True)

            # At 960 x 528 the five band surfaces are 44 px tall. Growth
            # goes into the bands, leaving the outer gutters and editors fixed.
            head_cells = [surface(chrome["cassette"], size(16, 4, False, True))]
            plot_cells = [spacer(h=4, grow_y=True)]
            for index, head in enumerate("ABCD"):
                gap = 3 if index == 0 else 2
                head_cells.extend((spacer(h=gap),
                                   painted_button(head, "HEAD", index, size(16, 4, False, True), 16, 4)))
                plot_cells.extend((
                    spacer(h=gap),
                    container([spacer(1), region_plot(head, size(1, 1, True, True)), spacer(1)],
                              size(1, 4, True, True), horizontal=True),
                ))
            wave = stack([container(plot_cells, stack_size(16, 29)), waveform(stack_size(16, 29))],
                         size(16, 29, True, True))
            chart = container([spacer(4), container(head_cells, size(16, 29, False, True)), wave, spacer(4)],
                              size(0, 29, True, True), horizontal=True)

            def section(title, keys, width):
                cells = [spacer(4)]
                for index, key in enumerate(keys):
                    chooser = key in ("engine", "direction")
                    reference_width = 18 if key == "direction" else 16
                    cell_width = reference_width - 8
                    widgets = [label(captions[key], size(cell_width, 5, True))]
                    if chooser:
                        widgets.append(spacer(h=2))
                        widgets.extend(selected_controls(key, size(cell_width, 6, True), "choice"))
                    else:
                        widgets.append(spacer(h=1))
                        widgets.extend(selected_controls(key, size(cell_width, 9, True), "knob"))
                        widgets.append(spacer(h=1))
                        widgets.extend(selected_controls(key, size(cell_width, 5, True), "number"))
                    if index:
                        cells.append(spacer(2))
                    cells.append(container(widgets, size(cell_width, 22, True)))
                cells.append(spacer(4))
                row = container(cells, size(0, 22, True), horizontal=True)
                heading = container([spacer(4), label(title, size(0, 6, True), 0)],
                                    size(0, 6, True), horizontal=True)
                body = container([spacer(h=2), heading, spacer(h=1), row], stack_size(0, 36))
                return stack([surface(chrome["section"], stack_size(0, 36)), body], size(width - 20, 36, True))

            groups = [
                section("PLAYBACK", ("start", "end", "speed", "pitch", "fade", "direction"), 116),
                section("GRAIN ENGINE", ("engine", "stretch", "grain"), 64),
                section("MIX", ("level", "pan"), 44),
            ]
            editor = container([spacer(4), groups[0], spacer(4), groups[1], spacer(4), groups[2], spacer(4)],
                               size(0, 36, True), horizontal=True)
            head_labels = [spacer(4)]
            for index, head in enumerate("ABCD"):
                item = label(f"HEAD {head}", size(32, 6), 0)
                expression(item, 6309, f"HEAD=={index}")
                head_labels.append(item)
            selected = container(head_labels, size(0, 6, True), horizontal=True)
            content = container([spacer(h=4), header, spacer(h=4), chart, spacer(h=4), selected,
                                 spacer(h=2), editor, spacer(h=4)], stack_size(0, 0))
            result["fields"]["root_item#6212"] = v("Object", stack(
                [surface(chrome["case"], stack_size(0, 0)), content], panel.grid_layout(0, 0, width, height)))
            result["fields"]["root_item#6212"]["value"]["fields"]["layout_settings#6226"] = v("NullObject")
        result["fields"].update({"name#6211": v("String", "Expanded" if expanded else "Main"),
                                 "width#6232": v("Int16", width), "height#6233": v("Byte", height),
                                 "width_is_resizeable#10404": v("Bool", expanded),
                                 "height_is_resizeable#10405": v("Bool", expanded),
                                 "expressions#6277": own(*expressions)})
        return result

    main, expanded = make_panel(False), make_panel(True)
    first = {"proxy_in_ports#177": own(audio_in, notes),
             "child_components#173": own(compensation, *params.values(), mix, *regions, core, *addresses, *tiles,
                                         quick, *drawings, *chrome.values(), *button_faces.values(),
                                         *direction_faces.values(), *dials.values()),
             "panels#6213": own(main, expanded), "proxy_out_ports#178": own(output)}
    body.update({"maximized_panel#7549": ref(expanded),
                 "is_allowed_to_show_maximized_panel#10663": v("Bool", True),
                 "prevent_sleep#14608": v("Bool", True)})
    identity = PROJECT["identity"]["uuid"]
    description = PROJECT["presentation"]["description"]
    tags = "stereo recording granular tape loop sampler"
    for key, val in (("device_name#386", "Spurlauf"), ("description#2057", description),
                     ("creator#387", "Polarity"), ("keywords#389", tags), ("category#390", "Audio FX")):
        body[key] = v("String", val)
    body["device_UUID#385"] = v("Uuid", identity)
    doc["body"]["fields"] = {**first, **{k: val for k, val in body.items() if k not in first}}
    meta = doc["metadata"]["fields"]
    for key, val in (("device_name", "Spurlauf"), ("preset_name", "Spurlauf"), ("device_id", identity),
                     ("device_description", description), ("device_category", "Audio FX"),
                     ("revision_id", identity), ("tags", tags), ("application_version_name", "6.1.7")):
        meta[key] = v("String", val)
    meta["device_uuid"] = v("Uuid", identity)
    objects = list(graph.iter_owned_objects(doc["body"]))
    ids = {id(o): i for i, o in enumerate(objects, 1)}
    for wrapper, target in bindings:
        if id(target) in ids:
            wrapper["value"] = ids[id(target)]
    for i, obj in enumerate(objects[1:], 2):
        if any(not 0 < r < i for r in graph.direct_refs(obj)):
            raise ValueError(f"Unresolved or forward reference on {obj['class_id']} at {i}")
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / PROJECT["output"]["path"])
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    args = parser.parse_args()
    inputs, profile = compiler_profiles.validate_inputs(args.compiler_inputs)
    compiler_profiles.require_target(profile, PROJECT["target"])
    codec, _ = compiler_profiles.document_parser(inputs, profile)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        folder = Path(tmp)
        binaries = {}
        for filename in PROJECT["sources"]["nitro"]:
            binary = folder / (filename + "bin")
            compiler_profiles.compile_source(HERE / filename, binary, args.compiler_inputs)
            binaries[filename] = binary.read_bytes()
        source = folder / "device.json"
        source.write_text(json.dumps(document(binaries, profile)), encoding="utf-8")
        candidate = folder / "candidate.bwdevice"
        graph.run([str(codec), "from-json", str(source), str(candidate)])
        graph.run([str(codec), "roundtrip", str(candidate)])
        candidate.replace(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
