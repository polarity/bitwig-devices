"""Build the source-only Chord Arp Note FX for Bitwig Studio 6.1.3."""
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
sys.path.insert(0, str(ROOT))

from devices.common import document_graph as graph, panel_helpers as panel, source_shell
from devices.common.hybrid_controls import DecimalSpec, compiled_ports, configure_decimal, make_port
from devices.common.standard_output import manifest_output, staged
from devices.halftime.current_format import integer_bars
from devices.normalizer import current_format as current
from scripts import compiler_profiles


NAME = "Chord Arp"
UUID = str(uuid5(NAMESPACE_URL, "https://github.com/polarity/bitwig.devices/devices/chord-arp/v1"))
DESCRIPTION = "Play held chord tones in an editable, song-synced rank pattern."
ARTIFACT = f"{NAME}.bwdevice"
REVISION = 4
WIDTH, HEIGHT = 168, 53
LEFT, COLUMN = 32, 8
RANGE_LEFT, RANGE_WIDTH = 22, 10
DICE_X, DICE_Y, DICE_SIZE = 52, 4, 6
RULER_TOP, RULER_HEIGHT = 11, 4
STEPS_TOP, GRID_TOP, ROW = 15, 19, 3
RANKS = tuple(f"rank_{step:02}" for step in range(1, 17))
LOOP_FIELDS = ("loop_start", "loop_end")
RANGE_FIELDS = ("rank_min", "rank_max")
RANDOMIZER_FIELDS = (*LOOP_FIELDS, *RANGE_FIELDS)
DEFAULT_RANKS = (1, 3, 1, 4) * 4
TRANSPORT = ("transport_playing", "beat_time", "beats_per_frame")
v, obj = panel.value, panel.obj


def shader_source() -> str:
    geometry = "\n".join((
        f"const float2 GRID_SIZE = float2({WIDTH}.0, {HEIGHT}.0);",
        *(f"const float {name} = {value}.0;" for name, value in (
            ("PATTERN_LEFT", LEFT), ("COLUMN", COLUMN), ("RULER_TOP", RULER_TOP),
            ("RULER_HEIGHT", RULER_HEIGHT), ("STEPS_TOP", STEPS_TOP),
            ("GRID_TOP", GRID_TOP), ("ROW", ROW),
            ("RANGE_LEFT", RANGE_LEFT), ("RANGE_WIDTH", RANGE_WIDTH),
            ("DICE_X", DICE_X), ("DICE_Y", DICE_Y), ("DICE_SIZE", DICE_SIZE),
        )),
    ))
    return (HERE / "panel.sksl").read_text(encoding="utf-8").replace("/* PANEL_GEOMETRY */", geometry)


def configure_core(atom: dict, binary: bytes, name: str, inputs: tuple, outputs: tuple) -> None:
    component, ports = compiled_ports(binary, native_note_abi=True)
    if component != name:
        raise ValueError(f"Expected Nitro component {name}, found {component}")
    for is_input, key, expected in ((True, "nitro_inputs#15756", inputs),
                                    (False, "nitro_outputs#15757", outputs)):
        actual = tuple((p["name#8557"], p["kind#8561"], p["channel_count#8559"]) for p in ports[is_input])
        if actual != expected:
            raise ValueError(f"{name} {key} has unexpected port order or types: {actual}")
        panel.field(atom, key, [
            make_port(source_shell.nitro_port(kind=p["kind#8561"], channels=p["channel_count#8559"],
                                             output=not is_input), p)
            for p in ports[is_input]
        ])
    panel.field(atom, "code_storage#10421", list(b"\0" + binary))
    panel.field(atom, "is_code_storage_binary_ast#14616", True, "Bool")
    panel.field(atom, "use_code_path#11360", False, "Bool")
    panel.field(atom, "code_path#11357", "", "String")


def slider(bounds: tuple[int, int, int, int], title: str, *, horizontal: bool = False) -> dict:
    return obj(1685, "slider_panel_item", {
        "layout_settings#6226": v("Object", panel.grid_layout(*bounds)),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", title),
        "is_horizontal#6244": v("Bool", horizontal), "allow_jump#11134": v("Bool", True),
        "style#6263": v("Byte", 1), "color#7525": v("Int16", 999),
        "show_value_popup#10599": v("Bool", False),
    })


def trigger_atom(name: str, title: str) -> dict:
    return obj(239, "trigger_value_atom", {
        "settings#6194": v("Object", current.component_settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", name.upper()),
        "name#374": v("String", title), "short_name#821": v("String", title),
    })


def trigger_item(bounds: tuple[int, int, int, int], title: str, tooltip: str) -> dict:
    return obj(1880, "trigger_panel_item", {
        "layout_settings#6226": v("Object", panel.grid_layout(*bounds)),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", tooltip),
        "title#6241": v("String", title), "style#6694": v("Int32", 0),
    })


def integer_parameter(name: str, title: str, minimum: int, maximum: int, default: int,
                      *, postfix: str = "") -> dict:
    atom = integer_bars(v("Object", current.component_settings()))
    for key, value in (("preset_identifier#701", name.upper()), ("name#374", title),
                       ("short_name#821", title), ("value#828", default)):
        panel.field(atom, key, value)
    value_type = atom["fields"]["value_type#702"]["value"]
    for key, value in (("min#345", minimum), ("max#346", maximum), ("default_value#6956", default)):
        panel.field(value_type, key, value)
    if postfix:
        panel.field(value_type, "value_postfix#820", postfix, "String")
    return atom


def build_document(binary: bytes, randomizer_binary: bytes) -> dict:
    document = source_shell.note_effect()
    body = document["body"]
    proxy_slot = body["fields"]["proxy_in_ports#177"]["value"][1]
    note_input = proxy_slot["Object"]
    old = {item["class_id"]: item for item in graph.iter_owned_objects(body)}
    core, drawing, surface = (old[class_id] for class_id in (1721, 5512, 5517))
    randomizer = copy.deepcopy(core)
    bindings = []

    def bind(item: dict, key: str, target: dict) -> None:
        panel.field(item, key, 0, "ObjectRef")
        bindings.append((item["fields"][key], target))

    def wire(target: dict, output: int = 0) -> dict:
        connection = panel.connection(None, output)
        bind(connection["Object"], "source_component#248", target)
        return connection

    transport = obj(1839, "transport_component", {
        "settings#6194": v("Object", current.component_settings()),
        "use_double_precision_beattime#10070": v("Bool", True),
    })
    roll = trigger_atom("randomize", "Randomize")

    specs = {
        **{port: DecimalSpec(f"Step {index:02} Rank", port.upper(), 0, 8, default, 0)
           for index, (port, default) in enumerate(zip(RANKS, DEFAULT_RANKS), start=1)},
        "gate": DecimalSpec("Gate", "GATE", 0.05, 1, 0.70, 0),
    }
    parameters = {name: configure_decimal(old[289], spec) for name, spec in specs.items()}
    integers = {
        "loop_start": integer_parameter("loop_start", "Loop Start", 1, 16, 1),
        "loop_end": integer_parameter("loop_end", "Loop End", 1, 16, 16),
        "rank_min": integer_parameter("rank_min", "Minimum Random Rank", 0, 8, 0),
        "rank_max": integer_parameter("rank_max", "Maximum Random Rank", 0, 8, 8),
        "velocity_scale": integer_parameter("velocity_scale", "Velocity", 0, 100, 100, postfix="%"),
    }
    panel.field(parameters["gate"]["fields"]["value_type#702"]["value"], "unit#296", 1)
    for index, name in enumerate(RANKS):
        atom = parameters[name]
        atom.update(class_id=2037, class_name="settable_decimal_value_atom")
        panel.connections(atom, [wire(randomizer, index)])

    configure_core(randomizer, randomizer_binary, "chord_arp_randomizer",
                   tuple((name, 3, 1) for name in RANDOMIZER_FIELDS) + (("randomize", 2, 1),),
                   tuple((name, 2, 1) for name in RANKS))
    panel.connections(randomizer, [*(wire(integers[name]) for name in RANDOMIZER_FIELDS), wire(roll)])
    configure_core(core, binary, "chord_arp", tuple((name, 1, 1) for name in specs) + (
        *((name, 3, 1) for name in integers),
        ("transport_playing", 3, 1), ("beat_time", 1, 1), ("beats_per_frame", 1, 1), ("note_thru", 2, 0),
    ), (("ui_ranks", 1, 4), ("ui_playback", 1, 4), ("note_out", 2, 0)))
    # Keep the stream ownership used by the source-built Step Sequencer shell.
    note_wire = panel.connection()
    panel.field(note_wire["Object"], "source_component#248", note_input, "Object")
    proxy_slot.clear()
    proxy_slot["ObjectRef"] = 0
    panel.connections(core, [*(wire(atom) for atom in parameters.values()),
                             *(wire(atom) for atom in integers.values()),
                             *(wire(transport, index) for index in range(len(TRANSPORT))), note_wire])

    hits = []
    for index, name in enumerate(RANKS):
        item = slider((LEFT + index * COLUMN, GRID_TOP, COLUMN, 9 * ROW),
                      f"Step {index + 1:02}: 0 Rest, 1 Lowest, 8 Highest Rank")
        bind(item, "data_model#6220", parameters[name])
        hits.append(item)
    for index, (name, title) in enumerate((("loop_start", "Loop Start"), ("loop_end", "Loop End"))):
        half = RULER_HEIGHT // 2
        item = slider((LEFT, RULER_TOP + index * half, COLUMN * 16, half), title, horizontal=True)
        bind(item, "data_model#6220", integers[name])
        hits.append(item)
    half = RANGE_WIDTH // 2
    for index, (name, title) in enumerate((("rank_min", "Minimum Random Rank"), ("rank_max", "Maximum Random Rank"))):
        item = slider((RANGE_LEFT + index * half, GRID_TOP, half, 9 * ROW), title)
        bind(item, "data_model#6220", integers[name])
        hits.append(item)

    shader = shader_source()
    shader_hash = hashlib.sha256(shader.encode("utf-8")).hexdigest()[:16].upper()
    panel.field(drawing, "#16316", shader)
    panel.field(drawing, "preset_identifier#701", f"CHORD_ARP_DRAWING_{shader_hash}")
    panel.connections(drawing, [wire(core), wire(core, 1)] + [panel.connection() for _ in range(7)])
    panel.layout(surface, 0, 0, WIDTH, HEIGHT)
    bind(surface, "data_model#6220", drawing)

    roll_button = trigger_item((DICE_X, DICE_Y, DICE_SIZE, DICE_SIZE), "",
                               "Randomize only the steps in the loop using the selected ranks")
    bind(roll_button, "data_model#6220", roll)
    hits.append(roll_button)
    foreground = []
    for name, bounds, atom, title in (
        ("loop_start", (116, 5, 10, 5), integers["loop_start"], "Loop Start"),
        ("loop_end", (127, 5, 10, 5), integers["loop_end"], "Loop End"),
        ("gate", (138, 5, 10, 5), parameters["gate"], "Gate"),
        ("velocity_scale", (150, 5, 15, 5), integers["velocity_scale"], "Scale incoming note velocity (0–100%)"),
        ("rank_max", (14, 23, 7, 4), integers["rank_max"], "Maximum Random Rank (0 = Rest)"),
        ("rank_min", (14, 37, 7, 4), integers["rank_min"], "Minimum Random Rank (0 = Rest)"),
    ):
        field = current.number_item(0, panel.grid_layout(*bounds))
        panel.field(field, "is_enabled#6310", True)
        panel.field(field, "tooltip_text#6867", title)
        if name != "gate":
            panel.field(field, "is_integer#10294", True, "Bool")
        bind(field, "data_model#6220", atom)
        foreground.append(field)

    captions = [
        (NAME, (5, 2, 40, 5), False, False), ("1/16  SONG SYNC", (5, 7, 45, 3), True, False),
        ("START", (116, 2, 10, 3), True, True), ("END", (127, 2, 10, 3), True, True),
        ("GATE", (138, 2, 10, 3), True, True), ("VELOCITY", (150, 2, 15, 3), True, True),
        ("LOOP", (5, RULER_TOP, 10, 4), True, False), ("RANK", (5, STEPS_TOP, 10, 4), True, False),
        ("RANGE", (17, STEPS_TOP, 14, 4), True, True),
        ("MAX", (14, 20, 7, 3), True, True), ("MIN", (14, 41, 7, 3), True, True),
        ("HELD", (6, 47, 10, 5), True, False), ("LOOP", (70, 47, 10, 5), True, False),
        ("STEP", (100, 47, 10, 5), True, False),
    ]
    captions.extend((str(rank) if rank else "REST", (5, GRID_TOP + (8 - rank) * ROW, 8, ROW), True, False)
                    for rank in range(8, -1, -1))
    captions.extend((f"{index + 1:02}", (LEFT + index * COLUMN, STEPS_TOP, COLUMN, 4), True, True)
                    for index in range(16))
    for title, bounds, small, centered in captions:
        label = copy.deepcopy(old[1683])
        panel.layout(label, *bounds)
        panel.field(label, "text#6219", title)
        panel.field(label, "horizontal_alignment#6400", int(centered))
        if small:
            panel.field(label, "font#7188", 3, "Byte")
        foreground.append(label)

    panel.field(old[1681], "items#6221", [{"Object": item} for item in (*hits, surface, *foreground)])
    panel.field(old[1680], "width#6232", WIDTH)
    panel.field(old[1680], "height#6233", HEIGHT)
    panel.field(old[1680], "expressions#6277", [], "ObjectList")
    children = [transport, roll, *integers.values(), randomizer, *parameters.values(), core, drawing]
    panel.field(body, "child_components#173", [{"Object": item} for item in children])
    output = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    panel.connections(output, [wire(core, 2)])
    for key, data in {
        "device_UUID#385": UUID, "device_name#386": NAME, "creator#387": "Polarity",
        "description#2057": DESCRIPTION, "category#390": "Note FX",
        "keywords#389": "arpeggiator arp chord matrix trance edm",
    }.items():
        panel.field(body, key, data, "String")
    panel.field(body, "device_type#391", 1, "Byte")
    panel.field(body, "device_revision#13647", REVISION, "Byte")
    panel.field(body, "suggest_for_note_input#4846", True, "Bool")
    panel.field(body, "suggest_for_audio_input#4847", False, "Bool")
    panel.field(body, "prevent_sleep#14608", True, "Bool")
    metadata = document["metadata"]["fields"]
    for key, data in {
        "device_name": NAME, "preset_name": NAME, "device_id": UUID, "device_uuid": UUID,
        "device_description": DESCRIPTION, "device_type": "note_to_note", "device_category": "Note FX",
        "has_note_input": True, "has_note_output": True,
        "suggest_for_note_input": True, "suggest_for_audio_input": False,
        "tags": "arpeggiator arp chord matrix trance edm", "revision_no": REVISION,
        "revision_id": hashlib.sha1(f"{UUID}:{REVISION}".encode("ascii")).hexdigest(),
    }.items():
        metadata[key]["value"] = data

    objects = list(graph.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(objects, 1)}
    proxy_slot["ObjectRef"] = ids[id(note_input)]
    for reference, target in bindings:
        reference["value"] = ids[id(target)]
    assert all(1 <= ref <= len(objects) for item in objects for ref in graph.direct_refs(item))
    return document


def build_candidate(directory: Path, output: Path, compiler_inputs: Path) -> dict:
    inputs, profile = compiler_profiles.validate_inputs(compiler_inputs)
    project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
    compiler_profiles.require_target(profile, project["target"])
    codec, _ = compiler_profiles.document_parser(inputs, profile)
    directory.mkdir(parents=True, exist_ok=True)
    binaries = []
    for source in project["sources"]["nitro"]:
        binary = directory / Path(source).with_suffix(".nitrobin")
        compiler_profiles.compile_source(HERE / source, binary, compiler_inputs)
        binaries.append(binary.read_bytes())
    projection = directory / "chord-arp.json"
    projection.write_text(json.dumps(build_document(*binaries), ensure_ascii=False), encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    graph.run([str(codec), "from-json", str(projection), str(output)])
    graph.run([str(codec), "roundtrip", str(output)])
    return {"name": NAME, "uuid": UUID, "artifact": str(output), "artifact_sha256": graph.digest_file(output)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--out", type=Path, help="directory for the artifact and intermediate files")
    target.add_argument("--output", type=Path, help="artifact path for the external builder adapter")
    args = parser.parse_args()
    if args.out is not None:
        report = build_candidate(args.out, args.out / ARTIFACT, args.compiler_inputs)
    else:
        output = args.output or manifest_output(HERE, args.compiler_inputs)
        with staged(output) as directory:
            report = build_candidate(Path(directory), output, args.compiler_inputs)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
