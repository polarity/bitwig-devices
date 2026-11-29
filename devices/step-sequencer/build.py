"""Build the source-only Step Sequencer Note FX for Bitwig Studio 6.1.3."""
from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import tempfile
from uuid import NAMESPACE_URL, uuid5

from devices.common import document_graph as graph, source_shell
from devices.common import panel_helpers as panel
from devices.common.hybrid_controls import ChoiceSpec, DecimalSpec, configure_choice, configure_decimal, make_port
from devices.halftime.current_format import integer_bars
from devices.normalizer import current_format as current
from devices.prism.build import NATIVE_NOTE_EVENT_TYPE, compiled_ports
from scripts import compiler_profiles


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAME = "Step Sequencer"
UUID = str(uuid5(NAMESPACE_URL, "https://github.com/polarity/bitwig.devices/devices/step-sequencer/v1"))
REVISION = 4
DESCRIPTION = "Sixteen transport-synced steps with gate, velocity, pressure and pitch"
ARTIFACT = f"{NAME}.bwdevice"
SOURCE = HERE / "step_sequencer.nitro"
PACK_SOURCE = HERE / "step_value_pack.nitro"
DICE_SOURCE = HERE / "step_dice.nitro"
WIDTH, HEIGHT = 160, 53
STEP_COUNT, FIRST_X, STEP_PITCH, CELL_WIDTH = 16, 27, 8, 7
GATE_Y, VELOCITY_Y, PRESSURE_Y, PITCH_Y = 24, 29, 37, 45
FADER_HEIGHT = 7
RULER_Y = 13
NOTE_RECT = (FIRST_X - 1, PITCH_Y, STEP_PITCH * STEP_COUNT, 4)
HEADER_X, HEADER_Y, HEADER_PITCH, HEADER_WIDTH = 97, 4, 20, 17
RATES = ("1/4", "1/8", "1/16", "1/32", "Dotted 1/8", "Dotted 1/16",
         "Triplet 1/4", "Triplet 1/8", "Triplet 1/16")
TRANSPORT_PORTS = {"transport_playing": 0, "beat_time": 1, "beats_per_frame": 2}
TRANSPORT_KINDS = {"transport_playing": 3, "beat_time": 1, "beats_per_frame": 1}
v, obj = current.value, current.obj
DICE = {
    "gate": (20, GATE_Y, 4, 4),
    "velocity": (20, VELOCITY_Y + 2, 4, 4),
    "pressure": (20, PRESSURE_Y + 2, 4, 4),
    "note": (20, PITCH_Y, 4, 4),
}
GATE_MASK = DecimalSpec("Gate Roll Mask", "GATE_ROLL_MASK", 0, 65535, 0, 0)

# Four columns by six rows, one hexadecimal nibble per row.
GLYPHS = {
    "C": "788887", "D": "E9999E", "E": "F8E88F", "F": "F8E888", "G": "788B97",
    "A": "699F99", "B": "E99E9E", "#": "5F55F5", "-": "00E000",
    "0": "699996", "1": "262227", "2": "69128F", "3": "E1611E", "4": "99F111",
    "5": "F8E11E", "6": "78E996", "7": "F12244", "8": "696996", "9": "699716",
}


@dataclass(frozen=True)
class Control:
    port: str
    spec: DecimalSpec | ChoiceSpec
    kind: str
    bounds: tuple[int, int, int, int]


def step_controls() -> tuple[Control, ...]:
    controls = []
    for step in range(STEP_COUNT):
        x = FIRST_X + STEP_PITCH * step
        number = f"{step + 1:02}"
        controls.extend((
            Control(f"gate_{number}", ChoiceSpec(f"Gate {number}", f"GATE_{number}",
                    ("Off", "On"), int(step % 4 == 0)), "toggle", (x, GATE_Y, CELL_WIDTH, 4)),
            Control(f"velocity_{number}", DecimalSpec(f"Velocity {number}", f"VELOCITY_{number}",
                    1, 127, 100, 0), "slider", (x, VELOCITY_Y, CELL_WIDTH, FADER_HEIGHT)),
            Control(f"pressure_{number}", DecimalSpec(f"Pressure {number}", f"PRESSURE_{number}",
                    0, 1, 0, 1), "slider", (x, PRESSURE_Y, CELL_WIDTH, FADER_HEIGHT)),
            Control(f"pitch_{number}", DecimalSpec(f"Pitch {number}", f"PITCH_{number}",
                    0, 127, 60, 0), "number", (x, PITCH_Y, CELL_WIDTH, 4)),
        ))
    return tuple(controls)


CONTROLS = (*step_controls(),
    Control("rate", ChoiceSpec("Rate", "RATE", RATES, 2, False),
            "chooser", (HEADER_X + 1, HEADER_Y + 3, HEADER_WIDTH - 2, 4)),
    Control("loop_start", DecimalSpec("Loop Start", "LOOP_START", 1, 16, 1, 0),
            "integer", (HEADER_X + HEADER_PITCH + 1, HEADER_Y + 3, HEADER_WIDTH - 2, 4)),
    Control("loop_length", DecimalSpec("Loop Length", "LOOP_LENGTH", 1, 16, 16, 0),
            "integer", (HEADER_X + 2 * HEADER_PITCH + 1, HEADER_Y + 3, HEADER_WIDTH - 2, 4)),
)
CAPTIONS = (
    ("title", "STEP SEQUENCER", (13, 4, 68, 4), False),
    ("subtitle", "NOTE FX  /  TRANSPORT SYNC", (13, 8, 68, 3), True),
    ("rate-caption", "RATE", (HEADER_X + 1, HEADER_Y, HEADER_WIDTH - 2, 3), True),
    ("start-caption", "START", (HEADER_X + HEADER_PITCH + 1, HEADER_Y, HEADER_WIDTH - 2, 3), True),
    ("length-caption", "LENGTH", (HEADER_X + 2 * HEADER_PITCH + 1, HEADER_Y, HEADER_WIDTH - 2, 3), True),
    ("loop-caption", "LOOP", (5, RULER_Y, 19, 4), True),
    ("gate-caption", "GATE", (5, GATE_Y, 14, 4), True),
    ("velocity-caption", "VELOCITY", (5, VELOCITY_Y + 1, 14, 5), True),
    ("pressure-caption", "PRESSURE", (5, PRESSURE_Y + 1, 14, 5), True),
    ("pitch-caption", "NOTE", (5, PITCH_Y, 14, 4), True),
    *((f"step-{i + 1:02}", f"{i + 1:02}", (FIRST_X + STEP_PITCH * i, 19, CELL_WIDTH, 4), True)
      for i in range(STEP_COUNT)),
)
PACK_PORTS = tuple(f"pitch_{i + 1:02}" for i in range(STEP_COUNT)) + tuple(
    f"velocity_{i + 1:02}" for i in range(8))
PACK_OUTPUTS = ("packed_a", "packed_b")
DIRECT_CONTROLS = tuple(control for control in CONTROLS if control.port not in PACK_PORTS)
DICE_READS = ("loop_start", "loop_length", *(c.port for c in CONTROLS if c.kind == "toggle"))
DICE_TRIGGERS = tuple(f"roll_{lane}" for lane in DICE)
DICE_WRITES = ("gate_roll_mask", *(f"{lane}_{step:02}"
    for lane in ("velocity", "pressure", "pitch") for step in range(1, STEP_COUNT + 1)))
PORT_NAMES = (tuple(control.port for control in DIRECT_CONTROLS) + ("gate_roll_mask",) +
              PACK_OUTPUTS + tuple(TRANSPORT_PORTS))


def parameter_position(index: int) -> tuple[int, int]:
    return (32 + 152 * (index // STEP_COUNT), 16 + 14 * (index % STEP_COUNT))


def shader_source() -> str:
    preamble = "\n".join((
        f"const float2 GRID_SIZE = float2({WIDTH}.0, {HEIGHT}.0);",
        f"const float PATTERN_LEFT = {FIRST_X - 0.5};",
        f"const float COLUMN_WIDTH = {STEP_PITCH}.0;",
        f"const float PATTERN_WIDTH = {STEP_COUNT * STEP_PITCH}.0;",
        f"const float RULER_Y = {RULER_Y}.0;",
        f"const float GATE_Y = {GATE_Y}.0;",
        f"const float VELOCITY_Y = {VELOCITY_Y}.0;",
        f"const float PRESSURE_Y = {PRESSURE_Y}.0;",
        f"const float PITCH_Y = {PITCH_Y}.0;",
        f"const float2 CELL_SIZE = float2({CELL_WIDTH}.0, 4.0);",
        f"const float2 FADER_SIZE = float2({CELL_WIDTH}.0, {FADER_HEIGHT}.0);",
        f"const float2 HEADER_CARDS = float2({HEADER_X}.0, {HEADER_Y}.0);",
        f"const float2 HEADER_SIZE = float2({HEADER_WIDTH}.0, 7.0);",
        f"const float HEADER_PITCH = {HEADER_PITCH}.0;",
        f"const float DICE_X = {DICE['gate'][0]}.0;",
        "const float4 DICE_ROWS = float4(" + ", ".join(f"{bounds[1]}.0" for bounds in DICE.values()) + ");",
    ))
    return (HERE / "panel.sksl").read_text(encoding="utf-8").replace("/* PREAMBLE */", preamble)


def note_shader_source() -> str:
    x, _, width, height = NOTE_RECT
    preamble = [
        f"const float2 NOTE_GRID = float2({width}.0, {height}.0);",
        f"const float NOTE_LEFT = {FIRST_X - 0.5 - x};",
        f"const float STEP_WIDTH = {STEP_PITCH}.0;",
        f"const float STEP_COUNT = {STEP_COUNT}.0;",
        "float glyphWord(float index) {",
        *(f"    if (index == {i}.0) return {int(glyph, 16)}.0;" for i, glyph in enumerate(GLYPHS.values())),
        "    return 0.0;",
        "}",
    ]
    return (HERE / "note_names.sksl").read_text(encoding="utf-8").replace("/* PREAMBLE */", "\n".join(preamble))


def kind_for(control: Control) -> int:
    return 3 if control.kind in ("toggle", "chooser", "integer") else 1


def shader_painted(control: Control) -> bool:
    return control.kind in ("toggle", "slider", "number")


def toggle_atom(spec: ChoiceSpec) -> dict:
    default = bool(spec.default)
    return obj(87, "boolean_value_atom", {
        "settings#6194": v("Object", current.component_settings()),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", spec.identifier),
        "name#374": v("String", spec.name),
        "short_name#821": v("String", spec.name),
        "modulations_to_ignore#3826": v("String", ""),
        "value_type#702": v("Object", obj(198, "boolean_value_type", {
            "icon_name#4755": v("String", ""),
            "default_value#6957": v("Bool", default),
        })),
        "allow_automation#7489": v("Bool", True),
        "allow_modulation#7490": v("Bool", False),
        "value#210": v("Bool", default),
    })


def native_item(control: Control, chooser_template: dict) -> dict:
    layout = panel.grid_layout(*control.bounds)
    fields = {
        "layout_settings#6226": v("Object", layout),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", control.spec.name),
        "data_model#6220": v("ObjectRef", 0),
    }
    if control.kind == "toggle":
        return obj(1702, "toggle_button_panel_item", fields | {
            "title#6241": v("String", ""), "icon_name#6239": v("String", ""),
            "style#6240": v("Byte", 3), "label_style#6267": v("Byte", 0),
            "invert_value#6552": v("Bool", False), "is_selected#6719": v("Bool", False),
        })
    if control.kind == "slider":
        return obj(1685, "slider_panel_item", fields | {
            "is_horizontal#6244": v("Bool", False), "allow_jump#11134": v("Bool", True),
            "style#6263": v("Byte", 1), "color#7525": v("Int16", 999),
            "show_value_popup#10599": v("Bool", True),
        })
    if control.kind in ("number", "integer"):
        number = current.number_item(0, layout)
        number["fields"].update(fields)
        return number
    chooser = copy.deepcopy(chooser_template)
    chooser["fields"].update(fields)
    return chooser


def configure_core(atom: dict, binary: bytes, expected_name: str,
                   inputs: list[tuple[str, int, int]], outputs: list[tuple[str, int, int]]) -> None:
    component, ports = compiled_ports(binary)
    assert component == expected_name
    for direction, key, expected in ((True, "nitro_inputs#15756", inputs),
                                      (False, "nitro_outputs#15757", outputs)):
        assert [(p["name#8557"], p["kind#8561"], p["channel_count#8559"]) for p in ports[direction]] == expected
        for port in ports[direction]:
            if port["name#8557"] in ("note_thru", "note_out"):
                assert port["event_type#8566"] == NATIVE_NOTE_EVENT_TYPE and port["event_size#8565"] == 44
            elif port["kind#8561"] == 2:
                assert (port["event_type#8566"], port["event_size#8565"]) == (
                    ("void", 0) if direction else ("f32", 4))
        panel.field(atom, key, [
            make_port(source_shell.nitro_port(kind=p["kind#8561"], channels=p["channel_count#8559"],
                                             output=not direction), p)
            for p in ports[direction]
        ])
    panel.field(atom, "code_storage#10421", list(b"\0" + binary))
    panel.field(atom, "is_code_storage_binary_ast#14616", True, "Bool")
    panel.field(atom, "use_code_path#11360", False, "Bool")
    panel.field(atom, "code_path#11357", "", "String")


def integer_atom(spec: DecimalSpec) -> dict:
    atom = integer_bars(v("Object", current.component_settings()))
    for key, data in (("preset_identifier#701", spec.identifier), ("name#374", spec.name),
                      ("short_name#821", spec.name), ("value#828", int(spec.default))):
        panel.field(atom, key, data)
    value_type = atom["fields"]["value_type#702"]["value"]
    for key, data in (("min#345", int(spec.minimum)), ("max#346", int(spec.maximum)),
                      ("default_value#6956", int(spec.default))):
        panel.field(value_type, key, data)
    return atom


def build_document(binary: bytes, packed_values: bytes, dice_values: bytes) -> dict:
    document = source_shell.note_effect()
    body = document["body"]
    note_input_slot = body["fields"]["proxy_in_ports#177"]["value"][1]
    note_input = note_input_slot["Object"]
    old = {item["class_id"]: item for item in graph.iter_owned_objects(body)}
    core, drawing, surface = (old[class_id] for class_id in (1721, 5512, 5517))
    packer, dice = copy.deepcopy(core), copy.deepcopy(core)
    note_drawing, note_surface = copy.deepcopy(drawing), copy.deepcopy(surface)
    device_panel, grid = old[1680], old[1681]
    bindings = []

    def bind(item: dict, key: str, target: dict) -> None:
        panel.field(item, key, 0, "ObjectRef")
        bindings.append((item["fields"][key], target))

    def wire(target: dict, output: int = 0) -> dict:
        connection = panel.connection(None, output)
        bind(connection["Object"], "source_component#248", target)
        return connection

    transport = obj(1839, "transport_component", {
        "settings#6194": v("Object", current.component_settings(x=0, y=0)),
        "use_double_precision_beattime#10070": v("Bool", True),
    })
    parameters = {}
    hit_targets, foreground = [], []
    for index, control in enumerate(CONTROLS):
        if control.kind == "toggle":
            atom = toggle_atom(control.spec)
        elif control.kind == "chooser":
            atom = configure_choice(old[180], control.spec)
        elif control.kind == "integer":
            atom = integer_atom(control.spec)
        else:
            atom = configure_decimal(old[289], control.spec)
            atom.update(class_id=2037, class_name="settable_decimal_value_atom")
            if control.port.startswith("pressure_"):
                panel.field(atom["fields"]["value_type#702"]["value"], "unit#296", 1)
        settings = atom["fields"]["settings#6194"]["value"]
        desktop = settings["fields"]["desktop_settings#612"]["value"]
        x, y = parameter_position(index)
        panel.field(desktop, "x#17", x)
        panel.field(desktop, "y#18", y)
        parameters[control.port] = atom
        item = native_item(control, old[1714])
        bind(item, "data_model#6220", atom)
        (hit_targets if shader_painted(control) else foreground).append(item)

    gate_mask = configure_decimal(old[289], GATE_MASK)
    gate_mask.update(class_id=2037, class_name="settable_decimal_value_atom")
    panel.field(gate_mask, "allow_automation#7489", False)
    panel.field(gate_mask, "allow_modulation#7490", False)
    parameters["gate_roll_mask"] = gate_mask
    for output, name in enumerate(DICE_WRITES):
        panel.connections(parameters[name], [wire(dice, output)])

    triggers = {}
    for lane, bounds in DICE.items():
        name = f"roll_{lane}"
        title = f"Randomize {lane.title()}"
        trigger = obj(239, "trigger_value_atom", {
            "settings#6194": v("Object", current.component_settings()),
            "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
            "preset_identifier#701": v("String", name.upper()),
            "name#374": v("String", title), "short_name#821": v("String", title),
        })
        triggers[name] = trigger
        item = obj(1880, "trigger_panel_item", {
            "layout_settings#6226": v("Object", panel.grid_layout(*bounds)),
            "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
            "tooltip_text#6867": v("String", title),
            "title#6241": v("String", ""), "style#6694": v("Int32", 0),
        })
        bind(item, "data_model#6220", trigger)
        hit_targets.append(item)

    for identifier, title, bounds, small in CAPTIONS:
        label = copy.deepcopy(old[1683])
        panel.layout(label, *bounds)
        panel.field(label, "text#6219", title)
        panel.field(label, "horizontal_alignment#6400", int(identifier.startswith("step-")))
        if small:
            panel.field(label, "font#7188", 3, "Byte")
        foreground.append(label)

    configure_core(dice, dice_values, "step_dice",
                   [(name, 3, 1) for name in DICE_READS] + [(name, 2, 1) for name in DICE_TRIGGERS],
                   [(name, 2, 1) for name in DICE_WRITES])
    panel.connections(dice, [wire(parameters[name]) for name in DICE_READS] +
                      [wire(triggers[name]) for name in DICE_TRIGGERS])
    configure_core(packer, packed_values, "step_value_pack",
                   [(name, 1, 1) for name in PACK_PORTS], [(name, 1, 4) for name in PACK_OUTPUTS])
    panel.connections(packer, [wire(parameters[name]) for name in PACK_PORTS])
    configure_core(core, binary, "step_sequencer",
                   [(c.port, kind_for(c), 1) for c in DIRECT_CONTROLS] + [("gate_roll_mask", 1, 1)] +
                   [(name, 1, 4) for name in PACK_OUTPUTS] +
                   [(name, kind, 1) for name, kind in TRANSPORT_KINDS.items()] + [("note_thru", 2, 0)],
                   [("ui_a", 1, 4), ("ui_b", 1, 4), ("note_out", 2, 0)])
    # The note wire owns the parent proxy, and the root slot references it.
    # Keep the generator on the Note FX path used by incoming notes.
    note_wire = panel.connection()
    panel.field(note_wire["Object"], "source_component#248", note_input, "Object")
    panel.connections(core, [wire(parameters[c.port]) for c in DIRECT_CONTROLS] + [wire(gate_mask)] +
                      [wire(packer, 0), wire(packer, 1)] +
                      [wire(transport, index) for index in TRANSPORT_PORTS.values()] + [note_wire])
    note_input_slot.clear()
    note_input_slot["ObjectRef"] = 0
    for model, item, source, shader, bounds in (
        (drawing, surface, core, shader_source(), (0, 0, WIDTH, HEIGHT)),
        (note_drawing, note_surface, packer, note_shader_source(), NOTE_RECT),
    ):
        panel.field(model, "#16316", shader)
        drawing_hash = hashlib.sha256(shader.encode("utf-8")).hexdigest()[:16].upper()
        panel.field(model, "preset_identifier#701", f"STEP_SEQ_DRAWING_{drawing_hash}")
        panel.connections(model, [wire(source, 0), wire(source, 1)] + [panel.connection() for _ in range(7)])
        panel.layout(item, *bounds)
        bind(item, "data_model#6220", model)
    panel.field(grid, "items#6221", [{"Object": item}
        for item in (*hit_targets, surface, note_surface, *foreground)])
    panel.field(device_panel, "width#6232", WIDTH)
    panel.field(device_panel, "height#6233", HEIGHT)
    panel.field(device_panel, "expressions#6277", [], "ObjectList")

    # The dice only read untouched parameters. Their write targets precede the
    # value packer and playback core, so every graph connection points back.
    children = [transport, *triggers.values(),
                *(atom for name, atom in parameters.items() if name not in DICE_WRITES),
                dice, *(parameters[name] for name in DICE_WRITES),
                packer, core, drawing, note_drawing]
    panel.field(body, "child_components#173", [{"Object": item} for item in children])
    proxy = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    panel.connections(proxy, [wire(core, 2)])
    for key, data in {
        "device_UUID#385": UUID, "device_name#386": NAME, "creator#387": "Polarity",
        "description#2057": DESCRIPTION, "category#390": "Note FX",
        "keywords#389": "sequencer pattern step note generator",
    }.items():
        panel.field(body, key, data, "String")
    panel.field(body, "device_type#391", 1, "Byte")
    panel.field(body, "device_revision#13647", REVISION, "Byte")
    panel.field(body, "suggest_for_note_input#4846", True, "Bool")
    panel.field(body, "suggest_for_audio_input#4847", False, "Bool")
    panel.field(body, "prevent_sleep#14608", True, "Bool")
    meta = document["metadata"]["fields"]
    for key, data in {
        "device_name": NAME, "preset_name": NAME, "device_id": UUID, "device_uuid": UUID,
        "device_description": DESCRIPTION, "device_type": "note_to_note", "device_category": "Note FX",
        "has_note_output": True, "suggest_for_note_input": True, "suggest_for_audio_input": False,
        "tags": "sequencer pattern step note generator",
        "revision_no": REVISION, "revision_id": hashlib.sha1(f"{UUID}:{REVISION}".encode("ascii")).hexdigest(),
    }.items():
        meta[key]["value"] = data

    objects = list(graph.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(objects, 1)}
    note_input_slot["ObjectRef"] = ids[id(note_input)]
    for reference, target in bindings:
        reference["value"] = ids[id(target)]
    assert all(1 <= ref <= len(objects) for item in objects for ref in graph.direct_refs(item))
    return document


def build_candidate(output: Path, compiler_inputs: Path, *, artifact: Path | None = None) -> dict:
    inputs, profile = compiler_profiles.validate_inputs(compiler_inputs)
    project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
    compiler_profiles.require_target(profile, project["target"])
    codec, _ = compiler_profiles.document_parser(inputs, profile)
    output.mkdir(parents=True, exist_ok=True)
    ast = output / "step_sequencer.nitrobin"
    pack_ast = output / "step_value_pack.nitrobin"
    dice_ast = output / "step_dice.nitrobin"
    evidence = compiler_profiles.compile_source(SOURCE, ast, compiler_inputs)
    pack_evidence = compiler_profiles.compile_source(PACK_SOURCE, pack_ast, compiler_inputs)
    dice_evidence = compiler_profiles.compile_source(DICE_SOURCE, dice_ast, compiler_inputs)
    document = build_document(ast.read_bytes(), pack_ast.read_bytes(), dice_ast.read_bytes())
    projection = output / "step-sequencer.json"
    projection.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    artifact = artifact or output / ARTIFACT
    artifact.parent.mkdir(parents=True, exist_ok=True)
    graph.run([str(codec), "from-json", str(projection), str(artifact)])
    graph.run([str(codec), "roundtrip", str(artifact)])
    report = {"name": NAME, "uuid": UUID, "artifact": str(artifact),
              "artifact_sha256": graph.digest_file(artifact), "compiler_evidence": [evidence, pack_evidence, dice_evidence],
              "target": project["target"], "host_verification": "not-live-tested"}
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    parser.add_argument("--output", type=Path, help="artifact path for the external builder adapter")
    args = parser.parse_args()
    if not args.compiler_inputs:
        parser.error("--compiler-inputs is required to build a device")
    if args.out and not args.output:
        print(json.dumps(build_candidate(args.out, args.compiler_inputs), indent=2))
        return
    if not args.output:
        from devices.common.standard_output import manifest_output
        args.output = manifest_output(HERE, args.compiler_inputs)
    # Keep intermediate files out of the artifact's folder.
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=args.output.parent) as staging:
        print(json.dumps(build_candidate(Path(staging), args.compiler_inputs, artifact=args.output), indent=2))


if __name__ == "__main__":
    main()
