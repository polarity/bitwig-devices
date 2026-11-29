"""Build the Stutter Audio FX from original Nitro and panel sources."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
from uuid import NAMESPACE_URL, uuid5

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devices.common import document_graph as graph, panel_helpers as panel, source_shell
from devices.common.hybrid_controls import (
    ChoiceSpec, DecimalSpec, compiled_ports, configure_choice, configure_decimal, make_port,
)
from devices.common.standard_output import manifest_output, staged
from devices.normalizer import current_format as current
from scripts import compiler_profiles, project_contracts

NAME = "Stutter"
UUID = str(uuid5(NAMESPACE_URL, "https://github.com/polarity/bitwig.devices/devices/stutter/v1"))
DESCRIPTION = "Rearranges incoming audio on a tempo-synced slice timeline with repeats, reverse, tape stops, scratch, stutter and mute."
TAGS = "beat repeat buffer glitch reverse stutter tape stop"
WIDTH, HEIGHT = 192, 53
REVISION = 13
DRAWING_ID = "STUTTER_DRAWING_796176669879CB63"
v, obj, field = panel.value, panel.obj, panel.field

MODES = ("Play", "Repeat", "Reverse", "Tape Stop", "Scratch", "Stutter", "Mute", "Off")
STRAIGHT_RATES = ("1/4", "1/8", "1/16", "1/32", "1/64")
# Preserve the existing choice IDs for saved patterns and automation.
RATES = tuple(rate + suffix for suffix in ("", "T", "D") for rate in STRAIGHT_RATES)
STARTS = (0, 4, 12, 16, 20, 24, 28, 30)
DEFAULT_MODES = (0, 1, 2, 3, 0, 5, 7, 7)
SLOTS = range(1, len(STARTS) + 1)
PATTERN_TICKS = "(LENGTH.value == 0 ? 8.0 : (LENGTH.value == 1 ? 16.0 : (LENGTH.value == 2 ? 32.0 : 64.0)))"
SNAP_TICKS_EXPRESSION = "({grid} == 0 ? 4.0 : ({grid} == 1 ? 2.0 : 1.0))"
# Action scripts expose the parameter object. Panel expressions read its value directly.
SNAP_TICKS = SNAP_TICKS_EXPRESSION.format(grid="GRID.value")
PANEL_SNAP_TICKS = SNAP_TICKS_EXPRESSION.format(grid="GRID")
DICE_MODULUS = 65521
DICE_SEED = DecimalSpec("Dice Seed", "DICE_SEED", 0, DICE_MODULUS - 1, 2741, 0)

GLOBALS = (
    ChoiceSpec("Length", "LENGTH", ("1 beat", "2 beats", "4 beats", "8 beats"), 2),
    ChoiceSpec("Grid", "GRID", ("1/8", "1/16", "1/32"), 1),
    ChoiceSpec("Trigger", "TRIGGER_MODE", ("Always", "Fill", "Note")),
    ChoiceSpec("Every", "EVERY", ("2 bars", "4 bars", "8 bars", "16 bars"), 1),
    DecimalSpec("Swing", "SWING", 0, 1, 0, 2),
    DecimalSpec("Declick", "DECLICK", 0, 1, 0.5, 2),
    DecimalSpec("Chance", "CHANCE", 0, 1, 1, 2),
    DecimalSpec("Wander", "WANDER", 0, 1, 0, 2),
    DecimalSpec("Bass Bypass", "BASS_HZ", 0, 500, 0, 0),
    DecimalSpec("Mix", "MIX", 0, 1, 1, 2),
)


def selection_action(fraction):
    """Select the last active marker at or before this graph column."""
    cursor = f"({fraction:.7f} * {PATTERN_TICKS})"
    # Bind the snapped/sorted selection to the same parameter values the DSP
    # reads. Compare the source ticks to the nearest swung grid threshold.
    cell = f"({cursor} / {SNAP_TICKS}).floor"
    swung = f"({cell} - ({cell} / 2.0).floor * 2.0) * SWING.value * 0.49"
    threshold = f"(({cursor} / {SNAP_TICKS} - {cell} < {swung} ? {cell} - 0.5 : {cell} + 0.5) * {SNAP_TICKS})"
    starts = {slot: f"START_{slot}.value" for slot in SLOTS[1:]}
    cells = {slot: f"({start} / {SNAP_TICKS} + 0.5).floor" for slot, start in starts.items()}
    result = "0"
    for slot in SLOTS[1:]:
        comparisons = [f"MODE_{slot}.value != 7", f"{starts[slot]} < {threshold}"]
        for other in SLOTS[1:]:
            if other != slot:
                op = ">=" if other < slot else ">"
                comparisons.append(f"(MODE_{other}.value == 7 || {cells[slot]} {op} {cells[other]} || {starts[other]} >= {threshold})")
        result = f"({' && '.join(comparisons)} ? {slot - 1} : {result})"
    return f"SELECTED_SLICE.set_value({result})"


def insert_action(fraction):
    """Activate the first free slot at an unused grid position."""
    target_cell = f"({fraction:.7f} * {PATTERN_TICKS} / {SNAP_TICKS}).floor"
    tick = f"({target_cell} * {SNAP_TICKS})"
    occupied = " || ".join(
        f"(MODE_{slot}.value != 7 && (START_{slot}.value / {SNAP_TICKS} + 0.5).floor == {target_cell})"
        for slot in SLOTS[1:]
    )
    statements = []
    # Checking from the last slot backwards prevents an insertion from
    # making a later slot eligible within the same action.
    for slot in reversed(SLOTS[1:]):
        first_free = " && ".join(
            [*(f"MODE_{earlier}.value != 7" for earlier in range(2, slot)), f"MODE_{slot}.value == 7"]
        )
        valid = f"{first_free} && {target_cell} > 0.0 && !({occupied})"
        values = (
            (f"START_{slot}", tick), (f"RATE_{slot}", 2),
            (f"LEVEL_{slot}", "1.0" if slot <= 6 else 2),
            (f"TONE_{slot}", "0.0" if slot <= 6 else 1),
            ("SELECTED_SLICE", slot - 1), (f"MODE_{slot}", 0),
        )
        # Apply mode last so the slot stays eligible until its values are set.
        for identifier, value in values:
            statements.append(f"{valid} ? {identifier}.set_value({value}) : 0")
    return ";".join(statements)


def dice_action():
    """Generate one click action that writes a grid-aligned slice pattern."""
    multiplier, increment = 1, 0

    def draw(width):
        nonlocal multiplier, increment
        multiplier = multiplier * 137 % DICE_MODULUS
        increment = (increment * 137 + 18731) % DICE_MODULUS
        value = f"(DICE_SEED.value * {multiplier}.0 + {increment}.0)"
        remainder = f"({value} - ({value} / {DICE_MODULUS}.0).floor * {DICE_MODULUS}.0)"
        return f"({remainder} * ({width}) / {DICE_MODULUS}.0).floor"

    def choose(choices):
        # Native choice setters receive integer literals. Floor returns a double
        # in Ramona, so a numeric draw must be mapped to the stored choice IDs.
        index = draw(len(choices))
        result = str(choices[-1])
        for boundary, choice in reversed(list(enumerate(choices[:-1], start=1))):
            result = f"({index} < {boundary}.0 ? {choice} : {result})"
        return result

    cells = f"({PATTERN_TICKS} / {SNAP_TICKS})"
    maximum = f"({cells} < 8.0 ? {cells} : 8.0)"
    count = f"(2.0 + {draw(f'{maximum} - 1.0')})"
    statements = []
    for slot in SLOTS:
        active = f"{slot}.0 <= {count}"
        if slot > 1:
            lower = f"({slot - 1}.0 * {cells} / {count}).floor"
            upper = f"({slot}.0 * {cells} / {count}).floor"
            start = f"(({lower} + {draw(f'{upper} - {lower}')}) * {SNAP_TICKS})"
            statements.append(f"{active} ? START_{slot}.set_value({start}) : 0")

        # The first slice always supplies an audible effect. Further slices
        # favor repeats and stutters, with occasional dry sections and rests.
        modes = (1, 2, 3, 4, 5) if slot == 1 else (0, 0, 1, 1, 1, 2, 2, 3, 4, 5, 5, 6)
        mode = choose(modes)
        if slot > 1:
            mode = f"({active} ? {mode} : 7)"
        statements.append(f"MODE_{slot}.set_value({mode})")
        statements.append(f"RATE_{slot}.set_value({choose(tuple(range(len(RATES))))})")
        level = choose((0.75, 0.875, 1.0, 1.0)) if slot <= 6 else choose((1, 2, 2, 2))
        # Ramona's unary minus rejects decimal literals. Offset a positive draw.
        tone = f"({choose((0.0, 0.25, 0.5, 0.5, 0.75, 1.0))} - 0.5)" if slot <= 6 else choose((0, 1, 1, 1, 2))
        statements.extend((f"LEVEL_{slot}.set_value({level})", f"TONE_{slot}.set_value({tone})"))

    # Advance past every draw in this pattern. The stored seed changes only
    # here, after all expressions have read the same seed for this click.
    multiplier = multiplier * 137 % DICE_MODULUS
    increment = (increment * 137 + 18731) % DICE_MODULUS
    next_seed = f"(DICE_SEED.value * {multiplier}.0 + {increment}.0)"
    statements.append(f"DICE_SEED.set_value({next_seed} - ({next_seed} / {DICE_MODULUS}.0).floor * {DICE_MODULUS}.0)")
    statements.append("SELECTED_SLICE.set_value(0)")
    return ";".join(statements)


def build_document(binary: bytes, shader: str) -> dict:
    document = source_shell.audio_effect()
    body = document["body"]
    old_objects = list(graph.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(old_objects, 1)}

    def object_of(class_id):
        return next(item for item in old_objects if item["class_id"] == class_id)

    device_panel, grid = object_of(1680), object_of(1681)
    core, drawing, surface = object_of(1721), object_of(5512), object_of(5517)
    choice_template, decimal_template = object_of(180), object_of(289)
    label_template, popup_template = object_of(1683), object_of(1714)
    input_atom, compensation = object_of(2000), object_of(1371)
    controls = {}
    items = [surface]
    bindings = []
    expressions = []

    def bind(item, key, target):
        field(item, key, 0, "ObjectRef")
        bindings.append((item["fields"][key], target))

    def wire(target, output=0):
        connection = panel.connection(None, output)
        bind(connection["Object"], "source_component#248", target)
        return connection

    def add_parameter(spec):
        if isinstance(spec, ChoiceSpec):
            atom = configure_choice(choice_template, spec)
        else:
            atom = configure_decimal(decimal_template, spec)
        controls[spec.identifier] = atom

    def label(text, x, y, width, alignment=1):
        item = copy.deepcopy(label_template)
        panel.layout(item, x, y, width, 3)
        field(item, "text#6219", text)
        field(item, "horizontal_alignment#6400", alignment)
        items.append(item)
        return item

    def widget(identifier, tooltip, x, y, width):
        atom = controls[identifier]
        bounds = panel.grid_layout(x, y, width, 4)
        if atom["class_id"] == 180:
            item = copy.deepcopy(popup_template)
            panel.layout(item, x, y, width, 4)
            field(item, "style#6266", 0)
        else:
            item = current.number_item(0, bounds)
            field(item, "is_enabled#6310", True)
        field(item, "tooltip_text#6867", tooltip)
        bind(item, "data_model#6220", atom)
        items.append(item)
        return item

    def expression(item, attribute, source):
        expression = obj(1728, "panel_expression", {
            "expression#6274": v("String", source), "attribute_id#6316": v("Int16", attribute),
        })
        bind(expression, "panel_item#6275", item)
        expressions.append({"Object": expression})

    def visible(item, condition, default):
        field(item, "is_visible#6309", default, "Bool")
        expression(item, 6309, condition)

    def click_area(x, y, width, height, click, double_click="", caption="", description="Select slice"):
        # Clickable containers use stack layout. Their native minimum size
        # is derived from their children, so even invisible hit areas need
        # a child with an explicit size.
        item = copy.deepcopy(label_template)
        field(item, "layout_settings#6226", obj(1803, "stack_panel_item_layout_settings", {
            "width#6217": v("Int16", width), "height#6218": v("Int16", height),
        }))
        field(item, "text#6219", caption)
        return obj(3405, "clickable_container_panel_item", {
            "layout_settings#6226": v("Object", panel.grid_layout(x, y, width, height)),
            "items#6221": v("ObjectList", [{"Object": item}]),
            "border_style#6228": v("Byte", 0), "brightness#6245": v("Byte", 0),
            "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
            "click_description#11122": v("String", description),
            "click_action#10185": v("String", click), "doubleclick_action#10186": v("String", double_click),
            "doubleclick_description#11123": v("String", "Insert slice" if double_click else ""),
        })

    def drag_boundary(slot):
        start = f"START_{slot}"
        cell = f"({start} / {PANEL_SNAP_TICKS} + 0.5).floor"
        swung_offset = f"({cell} - ({cell} / 2.0).floor * 2.0) * SWING * 0.49"
        snapped = f"(({start}.value / {SNAP_TICKS} + 0.5).floor * {SNAP_TICKS})"
        last = f"({PATTERN_TICKS} - {SNAP_TICKS})"
        bounded = f"{snapped} < {SNAP_TICKS} ? {SNAP_TICKS} : ({snapped} > {last} ? {last} : {snapped})"
        boundary = obj(1807, "display_line_panel_item", {
            "layout_settings#6226": v("Object", obj(1803, "stack_panel_item_layout_settings", {
                "width#6217": v("Int16", 0), "height#6218": v("Int16", 0),
            })),
            "is_enabled#6310": v("Bool", True), "is_interactive#6499": v("Bool", True),
            "limit_to_display_range#11117": v("Bool", True), "color#6518": v("Byte", 6),
            # Bitwig names the drag axis here. An X-axis line is vertical.
            "is_horizontal#6498": v("Bool", True), "offset#6497": v("Double", 0.0),
            "press_action#10779": v("String", f"SELECTED_SLICE.set_value({slot - 1})"),
            "release_action#10888": v("String", f"START_{slot}.set_value({bounded})"),
        })
        bind(boundary, "component#6503", controls[start])
        # The host drag writes the raw position. Keep its hit target aligned
        # with the quantized line that the opaque shader paints over it.
        expression(boundary, 6497, f"({cell} + {swung_offset}) * {PANEL_SNAP_TICKS} - {start}")
        return boundary

    def editor_plot(ticks, length_index):
        boundaries = []
        for slot in SLOTS[1:]:
            boundary = drag_boundary(slot)
            visible(boundary, f"MODE_{slot} != 7 && START_{slot} < {ticks}",
                    DEFAULT_MODES[slot - 1] != 7 and STARTS[slot - 1] < ticks)
            boundaries.append({"Object": boundary})
        plot = obj(1804, "display_panel_item", {
            "layout_settings#6226": v("Object", panel.grid_layout(2, 9, 188, 24)),
            "items#6221": v("ObjectList", boundaries), "border_style#6228": v("Byte", 0),
            "brightness#6245": v("Byte", 0), "x_min#6504": v("Double", 0.0),
            "x_max#6505": v("Double", float(ticks)), "x_domain#6506": v("Byte", 0),
            "x_unit#6507": v("Byte", 0), "y_min#6508": v("Double", 0.0),
            "y_max#6509": v("Double", 1.0), "y_domain#6510": v("Byte", 0),
            "y_unit#6511": v("Byte", 0),
            **{f"{side}_margin_visible#{key}": v("Bool", False)
               for side, key in zip(("left", "right", "top", "bottom"), range(10289, 10293))},
        })
        visible(plot, f"LENGTH == {length_index}", length_index == 2)
        return plot

    for index, spec in enumerate(GLOBALS):
        add_parameter(spec)
        x = 3 + index * 19
        label("BASS Hz" if spec.identifier == "BASS_HZ" else spec.name.upper(), x, 1, 16)
        widget(spec.identifier, spec.name, x, 4, 16)

    for slot, start, mode in zip(SLOTS, STARTS, DEFAULT_MODES, strict=True):
        condition = f"SELECTED_SLICE == {slot - 1}"
        visible(label(f"SLICE {slot}", 3, 36, 21), condition, slot == 1)
        modes = MODES[:-1] if slot == 1 else MODES
        if slot > 1:
            identifier = f"START_{slot}"
            add_parameter(DecimalSpec(f"Slice {slot} Start", identifier, 1, 63, start, 1))
        specs = (
            ChoiceSpec(f"Slice {slot} Mode", f"MODE_{slot}", modes, mode),
            ChoiceSpec(f"Slice {slot} Rate", f"RATE_{slot}", RATES, 2),
            (DecimalSpec(f"Slice {slot} Level", f"LEVEL_{slot}", 0, 2, 1, 2) if slot <= 6 else
             ChoiceSpec(f"Slice {slot} Level", f"LEVEL_{slot}", ("0%", "50%", "100%", "150%", "200%"), 2)),
            (DecimalSpec(f"Slice {slot} Tone", f"TONE_{slot}", -1, 1, 0, 2) if slot <= 6 else
             ChoiceSpec(f"Slice {slot} Tone", f"TONE_{slot}", ("Dark", "Open", "Thin"), 1)),
        )
        for spec in specs:
            add_parameter(spec)
        for prefix, x, width, hint in (
            ("MODE", 28, 29, "Playback mode"), ("RATE", 62, 19, "Repeat, Scratch and Stutter rate"),
            ("LEVEL", 85, 18, "Slice gain, 1.00 is unity"), ("TONE", 108, 18, "Slice tone"),
        ):
            visible(widget(f"{prefix}_{slot}", hint, x, 44, width), condition, slot == 1)
        if slot > 1:
            visible(widget(f"START_{slot}", "Start in 1/32 notes, snapped to Grid", 132, 44, 18), condition, False)
            remove = click_area(156, 47, 32, 4,
                                click=f"MODE_{slot}.set_value(7);SELECTED_SLICE.set_value(0)",
                                caption="Remove slice", description="Remove slice")
            visible(remove, condition, False)
            items.append(remove)

    for text, x, width in (("TYPE", 28, 29), ("RATE", 62, 19)):
        label(text, x + 1, 37, width - 1, alignment=0)
    for text, x in (("LEVEL", 85), ("TONE", 108), ("START", 132)):
        label(text, x, 37, 18)
    controls["SELECTED_SLICE"] = configure_choice(choice_template, ChoiceSpec(
        "Selected Slice", "SELECTED_SLICE", tuple(str(slot) for slot in SLOTS), automatable=False,
    ))
    dice_seed = configure_decimal(decimal_template, DICE_SEED)
    field(dice_seed, "allow_automation#7489", False, "Bool")
    field(dice_seed, "allow_modulation#7490", False, "Bool")
    dice = click_area(160, 34, 25, 13, dice_action(),
                      description="Randomize slice count, positions and effects")
    field(dice, "tooltip_text#6867", "Dice: randomize slices on the current Grid", "String")
    items.append(dice)
    # Boundary lines take precedence near their X positions. The two click
    # rows cover the remaining header and graph, including the former drag strip.
    timeline_actions = []
    for column in range(64):
        fraction = (column + 0.5) / 64
        left = 2 + round(column * 188 / 64)
        right = 2 + round((column + 1) * 188 / 64)
        select = selection_action(fraction)
        timeline_actions.append(click_area(left, 9, right - left, 3, select))
        timeline_actions.append(click_area(left, 12, right - left, 21, select, insert_action(fraction)))
    items[:0] = [*timeline_actions, *(editor_plot(8 << index, index) for index in range(4))]

    transport = obj(1839, "transport_component", {
        "settings#6194": v("Object", current.component_settings()),
        "use_double_precision_beattime#10070": v("Bool", True),
    })
    note_slot = body["fields"]["proxy_in_ports#177"]["value"][1]
    note_proxy = note_slot.pop("Object")
    note_connection = panel.connection()
    field(note_connection["Object"], "source_component#248", note_proxy, "Object")
    name, ports = compiled_ports(binary, native_note_abi=True)
    expected_inputs = ["in", "transport_playing", "beat_time", "beats_per_frame", "bar_length",
                       "note_in", *(name.lower() for name in controls)]
    assert name == "stutter" and [port["name#8557"] for port in ports[True]] == expected_inputs
    assert [(port["name#8557"], port["channel_count#8559"]) for port in ports[False]] == [
        ("out", 2), ("slices_a", 4), ("slices_b", 4),
    ]
    for direction, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
        field(core, key, [
            make_port(source_shell.nitro_port(kind=port["kind#8561"], channels=port["channel_count#8559"],
                                             output=not direction), port)
            for port in ports[direction]
        ])
    field(core, "code_storage#10421", list(b"\0" + binary))
    field(core, "is_code_storage_binary_ast#14616", True, "Bool")
    field(core, "use_code_path#11360", False, "Bool")
    field(core, "code_path#11357", "", "String")
    panel.connections(core, [wire(compensation), *(wire(transport, output) for output in (0, 1, 2, 9)),
                             note_connection, *(wire(atom) for atom in controls.values())])

    field(drawing, "#16316", shader)
    # Revision 8 projects store a compatible shader under this identifier.
    field(drawing, "preset_identifier#701", DRAWING_ID)
    field(drawing, "prevent_parent_from_sleeping#11002", False, "Bool")
    panel.connections(drawing, [wire(core, 1), wire(core, 2)] + [panel.connection() for _ in range(7)])
    panel.layout(surface, 0, 0, WIDTH, HEIGHT)
    bind(surface, "data_model#6220", drawing)
    field(grid, "items#6221", [{"Object": item} for item in items])
    field(device_panel, "width#6232", WIDTH)
    field(device_panel, "height#6233", HEIGHT)
    field(device_panel, "expressions#6277", expressions, "ObjectList")

    output = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    panel.connections(output, [wire(core)])
    children = [input_atom, compensation, transport, *controls.values(), core, drawing, dice_seed]
    field(body, "child_components#173", [{"Object": item} for item in children])
    for key, data in (("device_UUID#385", UUID), ("device_name#386", NAME),
                      ("description#2057", DESCRIPTION), ("category#390", "Audio FX"),
                      ("keywords#389", TAGS)):
        field(body, key, data, "String")
    field(body, "device_revision#13647", REVISION, "Byte")
    meta = document["metadata"]["fields"]
    for key, data in (("device_name", NAME), ("preset_name", NAME), ("device_id", UUID),
                      ("device_uuid", UUID), ("device_description", DESCRIPTION),
                      ("tags", TAGS), ("has_note_input", True),
                      ("revision_no", REVISION),
                      ("revision_id", hashlib.sha1(f"{UUID}:{REVISION}".encode("ascii")).hexdigest())):
        meta[key]["value"] = data

    objects = list(graph.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(objects, 1)}
    inherited = {old_ids[id(item)]: ids[id(item)] for item in objects if id(item) in old_ids}
    for item in objects:
        graph.update_direct_refs(item, lambda reference: inherited.get(reference, reference))
    note_slot["ObjectRef"] = ids[id(note_proxy)]
    for reference, target in bindings:
        reference["value"] = ids[id(target)]
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--project-file", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    inputs, profile = compiler_profiles.validate_inputs(args.compiler_inputs)
    project = project_contracts.load(args.project_file) if args.project_file else project_contracts.load_for(HERE, profile["platform"])
    compiler_profiles.require_target(profile, project["target"])
    codec, _ = compiler_profiles.document_parser(inputs, profile)
    artifact = (args.output or manifest_output(HERE, args.compiler_inputs)).resolve()
    with staged(artifact) as staging:
        ast = Path(staging) / "stutter.nitrobin"
        projection = Path(staging) / "stutter.json"
        compiler_profiles.compile_source(HERE / "stutter.nitro", ast, args.compiler_inputs)
        shader = (HERE / "panel.sksl").read_text(encoding="utf-8")
        document = build_document(ast.read_bytes(), shader)
        projection.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        graph.run([str(codec), "from-json", str(projection), str(artifact)])
    print(json.dumps({"artifact": str(artifact), "sha256": graph.digest_file(artifact)}))


if __name__ == "__main__":
    main()
