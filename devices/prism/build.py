"""Build Prism, an original note-generating Note FX device from local sources."""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import uuid

from bitwig_nitro import decompile_nitrobin, serialize_nitrobin
from devices.common import source_shell
from devices.filar.panel_layout import DICE_ICON_SVG
from devices.normalizer.current_format import component_settings


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


from devices.common import hybrid_controls as g  # noqa: E402
h, lab, v, obj = g.h, g.lab, g.v, g.obj

NAME = "Prism"
IDENTITY_SEED = "https://github.com/polarity/bitwig.devices/devices/prism/v1"
UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, IDENTITY_SEED))
REVISION = 3
NATIVE_NOTE_EVENT_TYPE = "{i32, i32, i32, float, i32, i32, i32, [ 16 x i8 ]}"
DESCRIPTION = "Scale-aware melody generator driven by per-degree probabilities"
CREATOR = "Polarity"
CATEGORY = "Note FX"

SOURCE = ROOT / "components/prism/prism_core.nitro"
# Prism deliberately owns exactly one Nitro core. Bitwig 6.1.3 analyses the
# cores of one device in parallel, and a cold parallel analysis can fail with
# "Recursion in semantic analysis" and take the audio engine down (observed
# 2026-11-10 with a three-core regenerate chain).

# Transport component output indices, observed in factory note devices.
TRANSPORT_PLAYING = 0
TRANSPORT_BEATS = 1
TRANSPORT_BEATS_PER_FRAME = 2
TRANSPORT_BAR_LENGTH = 9
TRANSPORT_KSIG_HASH = 15

RATES = (
    "1/4", "1/8", "1/16", "1/32",
    "Dotted 1/8", "Dotted 1/16",
    "Triplet 1/4", "Triplet 1/8", "Triplet 1/16",
)
LENGTHS = ("1/16", "1/8", "1/4", "1/2", "1/1")
PATTERNS = tuple(str(n) for n in range(1, 17))
ON_OFF = ("Off", "On")


class DecimalSpec:
    def __init__(self, name: str, identifier: str, minimum: float, maximum: float,
                 default: float, digits: int, unit: int = 0, tooltip: str = "") -> None:
        self.name = name
        self.identifier = identifier
        self.minimum = minimum
        self.maximum = maximum
        self.default = default
        self.digits = digits
        # Host unit 1 formats a normalized 0..1 value as a percentage.
        self.unit = unit
        self.tooltip = tooltip or name


class ChoiceSpec:
    def __init__(self, name: str, identifier: str, items: tuple[str, ...], default: int,
                 automatable: bool = True, tooltip: str = "") -> None:
        self.name = name
        self.identifier = identifier
        self.items = items
        self.default = default
        self.automatable = automatable
        self.tooltip = tooltip or name


PERCENT = 1

WEIGHTS = (
    ("Root", "WEIGHT_ROOT", 100.0),
    ("Second", "WEIGHT_SECOND", 55.0),
    ("Third", "WEIGHT_THIRD", 65.0),
    ("Fourth", "WEIGHT_FOURTH", 75.0),
    ("Fifth", "WEIGHT_FIFTH", 70.0),
    ("Sixth", "WEIGHT_SIXTH", 45.0),
    ("Seventh", "WEIGHT_SEVENTH", 35.0),
    ("Octave Up", "WEIGHT_OCTAVE", 25.0),
)
WEIGHT_NAMES = tuple(name for name, _identifier, _default in WEIGHTS)


def percent(name: str, identifier: str, default: float, tooltip: str) -> DecimalSpec:
    """A 0..100 % control stored normalized; the DSP rescales it per block."""
    return DecimalSpec(name, identifier, 0.0, 1.0, default / 100.0, 0, PERCENT, tooltip)


DECIMALS = tuple(
    [percent(name, identifier, default, f"Probability weight: {name.lower()} degree")
     for name, identifier, default in WEIGHTS]
    + [
        percent("Rest Chance", "REST_CHANCE", 10.0, "Chance that a step stays silent"),
        percent("Swing", "SWING", 0.0, "Delays every second step by up to half a step"),
        percent("Velocity Random", "VELOCITY_RANDOM", 40.0, "Spread of the generated velocity"),
        percent("Accent Chance", "ACCENT_CHANCE", 25.0, "Chance that a step is accented"),
        percent("Repeat Chance", "REPEAT_CHANCE", 25.0, "Chance to keep the last variation for another pass"),
        percent("Develop", "DEVELOP", 30.0, "Share of steps replaced from the degree weights each pass; 0 % plays the original"),
        DecimalSpec("Octave Base", "OCTAVE_BASE", 0.0, 8.0, 4.0, 0,
                    tooltip="Base octave of the root (4 = middle C)"),
        DecimalSpec("Octave Range", "OCTAVE_RANGE", 1.0, 4.0, 2.0, 0,
                    tooltip="Number of octaves used for random placement"),
    ]
)

CHOICES = (
    ChoiceSpec("Rate", "RATE", RATES, 2, tooltip="Step length"),
    ChoiceSpec("Pattern", "PATTERN", PATTERNS, 15, tooltip="Phrase length in steps"),
    ChoiceSpec("Mode", "MODE", ("Phrase", "Free"), 0,
               tooltip="Phrase plays the rolled phrase and its variations; Free rolls every step"),
    ChoiceSpec("Note Length", "NOTE_LENGTH", LENGTHS, 1, tooltip="Duration of each generated note"),
    ChoiceSpec("Note Set", "NOTE_SET", ("Scale", "Chromatic"), 0,
               tooltip="Diatonic scale degrees or chromatic semitones"),
    ChoiceSpec("Constrain", "CONSTRAIN", ON_OFF, 1, tooltip="Snap generated notes to the project key"),
    ChoiceSpec("Octave Offset", "OCTAVE_OFFSET", ("-2", "-1", "0", "+1", "+2"), 2,
               tooltip="Whole-octave transposition"),
)

# Control names are a flat namespace: every spec must own exactly one atom.
assert len({spec.name for spec in (*DECIMALS, *CHOICES)}) == len(DECIMALS) + len(CHOICES)
assert len({spec.identifier for spec in (*DECIMALS, *CHOICES)}) == len(DECIMALS) + len(CHOICES)

ALL_SPECS = (*DECIMALS, *CHOICES)

# Compiled Nitro port name for every port, in declaration order. These are the
# exact identifiers the DSP source declares.
PORT_NAMES = (
    "weight0", "weight1", "weight2", "weight3", "weight4", "weight5", "weight6", "weight7",
    "rate_type", "pattern_length", "mode", "note_length", "note_set",
    "octave_offset", "constrain_scale", "octave", "octave_range",
    "rest_chance", "swing", "velocity_random", "accent_chance", "repeat_chance", "develop",
    "beat_time", "beats_per_frame", "bar_length", "is_playing", "ksig_hash",
    "regenerate", "note_thru",
)

# Event port fed by the regenerate trigger atom (FILAR trigger shape).
TRIGGER_PORT = "regenerate"

# Ports driven by the host transport instead of a native control atom.
TRANSPORT_PORTS = {
    "beat_time": TRANSPORT_BEATS,
    "beats_per_frame": TRANSPORT_BEATS_PER_FRAME,
    "bar_length": TRANSPORT_BAR_LENGTH,
    "is_playing": TRANSPORT_PLAYING,
    "ksig_hash": TRANSPORT_KSIG_HASH,
}

# Control name feeding each port, in PORT_NAMES order. None marks non-controls.
PORT_CONTROL_NAMES = (
    "Root", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Octave Up",
    "Rate", "Pattern", "Mode", "Note Length", "Note Set",
    "Octave Offset", "Constrain", "Octave Base", "Octave Range",
    "Rest Chance", "Swing", "Velocity Random", "Accent Chance", "Repeat Chance", "Develop",
    None, None, None, None, None,
    None, None,
)

# Panel layout, in native grid units (one unit = four shader design units).
#
#   +---------------------------------------------------------+----------+
#   | P R I S M   probability melody generator                |          |
#   +------------------------+--------------------------------+ TIME     |
#   | SCALE DEGREES          |             wheel              |  RATE    |
#   |  eight vertical faders |  degree wedges, step ring,     |  STEPS   |
#   |  1 2 3 4 5 6 7 8       |  play head, last rolled degree |  GATE    |
#   +------------------------+--------------------------------+ PHRASE   |
#   | RHYTHM     DYNAMICS      PHRASE        REGISTER         |  LOOP    |
#   | REST SWING ACCENT VEL RND REPEAT DEVELOP OCTAVE RANGE   |  FREE    |
#   |                                                         | PITCH .. |
#   +---------------------------------------------------------+----------+
#
# Every native control renders on top of the opaque shader surface; the shader
# only draws section plates, rules and the read-only wheel.
WIDTH, HEIGHT = 120, 53
GRID_TO_DESIGN = 4
DESIGN_WIDTH, DESIGN_HEIGHT = WIDTH * GRID_TO_DESIGN, HEIGHT * GRID_TO_DESIGN
WHEEL_CENTER_GRID = (65, 21.5)
WHEEL_RADIUS_GRID = 11.5

SLIDER_Y, SLIDER_HEIGHT = 12, 20
# (name, x, y, width, height) for the eight probability faders.
WEIGHT_LAYOUT = tuple(
    (name, 5 + 5 * index, SLIDER_Y, 3, SLIDER_HEIGHT) for index, name in enumerate(WEIGHT_NAMES)
)
DEGREE_LABELS = ("1", "2", "3", "4", "5", "6", "7", "8")

KNOB_Y, KNOB_WIDTH, KNOB_HEIGHT = 41, 10, 7
KNOB_LABEL_Y = KNOB_Y + KNOB_HEIGHT
GROUP_CAPTION_Y = 37
# (group caption, ((control, short label), ...)) for the lower knob row.
KNOB_GROUPS = (
    ("RHYTHM", (("Rest Chance", "REST"), ("Swing", "SWING"))),
    ("DYNAMICS", (("Accent Chance", "ACCENT"), ("Velocity Random", "VEL RND"))),
    ("PHRASE", (("Repeat Chance", "REPEAT"), ("Develop", "DEVELOP"))),
    ("REGISTER", (("Octave Base", "OCTAVE"), ("Octave Range", "RANGE"))),
)


def group_x(group: int) -> int:
    return 3 + group * 21


NUMERIC_LAYOUT = tuple(
    (name, group_x(group) + KNOB_WIDTH * index, KNOB_Y, KNOB_WIDTH)
    for group, (_caption, members) in enumerate(KNOB_GROUPS)
    for index, (name, _short) in enumerate(members)
)
KNOB_LABELS = {name: short for _caption, members in KNOB_GROUPS for name, short in members}

# Right-hand column of indexed choosers, grouped as time, phrase and pitch.
CHOOSER_X, CHOOSER_WIDTH = 90, 27
CHOICE_ROWS = (
    ("Rate", 11, "RATE"), ("Pattern", 15, "STEPS"), ("Note Length", 19, "GATE"),
    ("Mode", 27, "MODE"),
    ("Note Set", 35, "NOTES"), ("Constrain", 39, "SNAP"), ("Octave Offset", 43, "OCT +/-"),
)
# The host does not draw a chooser's own title at this size (observed
# 2026-11-10), so each title is a native label left of a value-only chooser.
CHOOSER_TITLE_WIDTH = 11
CHOOSER_VALUE_X = CHOOSER_X + CHOOSER_TITLE_WIDTH
CHOOSER_VALUE_WIDTH = CHOOSER_WIDTH - CHOOSER_TITLE_WIDTH
CHOICE_LAYOUT = tuple((name, CHOOSER_VALUE_X, y, CHOOSER_VALUE_WIDTH) for name, y, _title in CHOICE_ROWS)
CHOOSER_GROUPS = (("TIME", 8), ("PHRASE", 24), ("PITCH", 32))


# The regenerate button and its dice icon sit in the wheel hub.
REGENERATE_RECT = (62, 19, 6, 5)
REGENERATE_TOOLTIP = "Roll a new phrase"

SMALL_FONT = 3
# (id, text, x, y, width, height, small font)
CAPTIONS = (
    ("label-title", "P R I S M", 3, 1, 22, 5, False),
    ("label-subtitle", "PROBABILITY MELODY GENERATOR", 25, 1, 46, 5, True),
    ("label-key", "KEY", 77, 1, 6, 5, True),
    ("label-degrees", "SCALE DEGREES", 3, 8, 30, 3, True),
    *((f"label-degree-{index + 1}", text, 4 + 5 * index, SLIDER_Y + SLIDER_HEIGHT + 1, 5, 3, True)
      for index, text in enumerate(DEGREE_LABELS)),
    *((f"label-group-{caption.lower()}", caption, group_x(group), GROUP_CAPTION_Y, 20, 3, True)
      for group, (caption, _members) in enumerate(KNOB_GROUPS)),
    *((f"label-knob-{KNOB_LABELS[name].lower().replace(' ', '-')}", KNOB_LABELS[name], x,
       KNOB_LABEL_Y, KNOB_WIDTH, 3, True)
      for name, x, _y, _width in NUMERIC_LAYOUT),
    *((f"label-title-{title.lower().replace(' ', '-').replace('+/-', 'shift')}", title, CHOOSER_X, y,
       CHOOSER_TITLE_WIDTH, 3, True)
      for _name, y, title in CHOICE_ROWS),
    *((f"label-chooser-{caption.lower()}", caption, CHOOSER_X, y, CHOOSER_WIDTH, 3, True)
      for caption, y in CHOOSER_GROUPS),
)

PREAMBLE = (
    f"const float2 DESIGN_SIZE = float2({DESIGN_WIDTH}., {DESIGN_HEIGHT}.);\n"
    f"const float2 WHEEL_CENTER = float2({WHEEL_CENTER_GRID[0] * GRID_TO_DESIGN:g}., "
    f"{WHEEL_CENTER_GRID[1] * GRID_TO_DESIGN:g}.);\n"
    f"const float WHEEL_RADIUS = {WHEEL_RADIUS_GRID * GRID_TO_DESIGN:g}.;\n"
)


def shader_source() -> str:
    return ((HERE / "panel.sksl").read_text(encoding="utf-8").replace("/* PREAMBLE */", PREAMBLE))


def compiled_ports(binary: bytes) -> tuple[str, dict[bool, list[dict]]]:
    """Read the compiled port ABI of a Nitro binary.

    The shared helper in ``devices/common/hybrid_controls.py`` assumes a single-component
    file without imports. Prism imports ``random`` and ``keysig``, so this walks
    the declaration list instead of indexing it.
    """
    ast = decompile_nitrobin(binary)
    declarations = ast.children[0]
    component = next(
        entry for entry in declarations
        if getattr(entry, "kind", None) == "ComponentDeclaration"
    )
    ports: dict[bool, list[dict]] = {True: [], False: []}
    for declaration in component.children[1]:
        if getattr(declaration, "kind", None) != "PortDeclaration":
            continue
        port_type, name = declaration.children[:2]
        is_input = port_type.kind.startswith("Input")
        kind = {"Audio": 1, "Event": 2, "Value": 3}[
            port_type.kind.removeprefix("Input").removeprefix("Output").removesuffix("PortType")
        ]
        dtype = port_type.children[0]
        channels = 1
        event_type = ""
        if dtype is not None:
            if dtype.kind == "VectorType":
                scalar, length = dtype.children
                channels, dtype = length.children[1], scalar
            scalar = "Float32Type" if dtype is None else dtype.kind
            if kind == 2:
                event_type = dtype.children[0] if scalar == "NamedType" else {
                    "Float32Type": "f32", "VoidType": "void"
                }.get(scalar, "")
        event_size = {"f32": 4, "NoteEvent": 44}.get(event_type, 0)
        if event_type == "NoteEvent":
            channels = 0
            event_type = NATIVE_NOTE_EVENT_TYPE
        ports[is_input].append({
            "name#8557": name, "channel_count#8559": channels,
            "index#8560": len(ports[is_input]), "kind#8561": kind,
            "is_input#8562": is_input,
            "is_double_precision#10071": kind == 1 and dtype is not None and dtype.kind == "Float64Type",
            "event_size#8565": event_size, "event_type#8566": event_type,
        })
    return component.children[0], ports


def transform(donor: dict, surface_document: dict, binary: bytes, shader: str) -> dict:
    d = copy.deepcopy(donor)
    body = d["body"]
    old = list(h.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(old, 1)}

    core = next(item for item in old if item["class_id"] == 1721)
    decimal_template = next(item for item in old if item["class_id"] == 289)
    choice_template = next(item for item in old if item["class_id"] == 180)
    note_out = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    audio_out = body["fields"]["proxy_in_ports#177"]["value"][0]["Object"]
    note_input = body["fields"]["proxy_in_ports#177"]["value"][1]["Object"]
    surface_donor = list(h.iter_owned_objects(surface_document["body"]))
    drawing = copy.deepcopy(next(item for item in surface_donor if item["class_id"] == 5512))
    surface = copy.deepcopy(next(item for item in surface_donor if item["class_id"] == 5517))

    knob_template = next(item for item in old if item["class_id"] == 1687)
    popup_template = next(item for item in old if item["class_id"] == 1714)
    label_template = next(item for item in old if item["class_id"] == 1683)
    panel = body["fields"]["panels#6213"]["value"][0]["Object"]
    grid = next(item for item in old if item["class_id"] == 1681)

    controls = {spec.name: g.configure_decimal(decimal_template, spec) for spec in DECIMALS}
    for spec in DECIMALS:
        g.set_existing(controls[spec.name]["fields"]["value_type#702"]["value"],
                       "unit#296", spec.unit, "Byte")
    controls.update({spec.name: g.configure_choice(choice_template, spec) for spec in CHOICES})

    bindings: list[tuple[dict, dict]] = []

    def bind(wrapper: dict, target: dict) -> None:
        wrapper["type"] = "ObjectRef"
        wrapper["value"] = 0
        bindings.append((wrapper, target))

    def connection(target: dict | None = None, source_output: int = 0, port: int = 0) -> dict:
        result = lab.connection(None, port)
        g.field(result["Object"], "outport_index#249", source_output, "Byte")
        if target is not None:
            bind(result["Object"]["fields"]["source_component#248"], target)
        return result

    component_name, ports = compiled_ports(binary)
    assert component_name == "prism_core", component_name
    assert [entry["name#8557"] for entry in ports[True]] == list(PORT_NAMES), [
        entry["name#8557"] for entry in ports[True]
    ]
    assert [entry["name#8557"] for entry in ports[False]] == ["ui_a", "ui_b", "note_out"]
    input_templates = [entry["Object"] for entry in core["fields"]["nitro_inputs#15756"]["value"]]
    output_templates = [entry["Object"] for entry in core["fields"]["nitro_outputs#15757"]["value"]]
    note_port_template = source_shell.nitro_port(kind=2, channels=0, output=True)
    audio_port_template = source_shell.nitro_port(kind=1, channels=4, output=True)

    def input_template(values: dict) -> dict:
        if values["kind#8561"] == 2:
            return source_shell.nitro_port(kind=2, channels=values["channel_count#8559"], output=False)
        if values["kind#8561"] == 3:
            return next(item for item in input_templates if item["fields"]["kind#8561"]["value"] == 3)
        return next(item for item in input_templates if item["fields"]["kind#8561"]["value"] == 1)

    core["fields"]["nitro_inputs#15756"]["value"] = [
        g.make_port(input_template(values), values) for values in ports[True]
    ]
    def output_template(values: dict) -> dict:
        if values["kind#8561"] == 2:
            return copy.deepcopy(note_port_template)
        if values["channel_count#8559"] == 4:
            return copy.deepcopy(audio_port_template)
        return next(
            item for item in output_templates
            if item["fields"]["kind#8561"]["value"] == 1
        )

    core["fields"]["nitro_outputs#15757"]["value"] = [
        g.make_port(output_template(values), values) for values in ports[False]
    ]
    core["fields"]["code_storage#10421"]["value"] = list(b"\0" + binary)
    g.set_existing(core, "is_code_storage_binary_ast#14616", True, "Bool")
    g.set_existing(core, "use_code_path#11360", False, "Bool")
    g.set_existing(core, "code_path#11357", "", "String")

    transport = obj(1839, "transport_component", {
        "settings#6194": copy.deepcopy(controls["Root"]["fields"]["settings#6194"]),
        "use_double_precision_beattime#10070": v("Bool", True),
    })
    trigger = obj(239, "", {
        "settings#6194": v("Object", component_settings()),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
    })
    for key, data in (("preset_identifier#701", "REGENERATE"), ("name#374", "Regenerate"),
                      ("short_name#821", "Regenerate")):
        g.field(trigger, key, data, "String")

    control_by_port = dict(zip(PORT_NAMES, PORT_CONTROL_NAMES))
    wired = []
    for name in PORT_NAMES:
        control = control_by_port[name]
        if name == TRIGGER_PORT:
            wired.append(connection(trigger, 0))
        elif name == "note_thru":
            # Own the parent proxy at the wire and reference it from the root.
            note_wire = connection()
            g.field(note_wire["Object"], "source_component#248", note_input, "Object")
            wired.append(note_wire)
        elif control is None:
            wired.append(connection(transport, TRANSPORT_PORTS[name]))
        else:
            wired.append(connection(controls[control]))
    lab.connections(core, wired)
    actual_wired = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    assert actual_wired == wired, "core connections are persisted in a different order"

    # Each four-lane output feeds one float4 drawing uniform.
    g.set_existing(drawing, "#16316", shader, "String")
    # The host restores shader source by preset key, so the key follows the source.
    revision = hashlib.sha256(shader.encode("utf-8")).hexdigest()[:16].upper()
    g.set_existing(drawing, "preset_identifier#701", f"PRISM_DRAWING_{revision}", "String")
    g.set_existing(drawing, "prevent_parent_from_sleeping#11002", False, "Bool")
    lab.connections(drawing, [connection(core, 0), connection(core, 1)]
                    + [connection() for _ in range(7)])
    bind(surface["fields"]["data_model#6220"], drawing)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)

    def layout_item(item: dict, x: int, y: int, width: int, height: int) -> dict:
        lab.layout(item, x, y, width, height)
        return item

    knob_count = [0]
    slider_count = [0]
    popup_count = [0]
    specs = {spec.name: spec for spec in ALL_SPECS}

    def slider(name: str, x: int, y: int, width: int, height: int) -> dict:
        # Vertical fader (class 1685), the host-verified Filar/Shard widget.
        item = obj(1685, "slider_panel_item", {
            "layout_settings#6226": v("Object", lab.grid_layout(x, y, width, height)),
            "is_visible#6309": v("Bool", True),
            "is_enabled#6310": v("Bool", True),
            "tooltip_text#6867": v("String", specs[name].tooltip),
            "help_id#10543": v("String", ""),
            "help_location#10546": v("Byte", 0),
            "data_model#6220": v("ObjectRef", 0),
            "is_horizontal#6244": v("Bool", False),
            "allow_jump#11134": v("Bool", True),
            "style#6263": v("Byte", 1),
            "color#7525": v("Int16", 999),
            "show_value_popup#10599": v("Bool", True),
            "show_value_popup_above#12358": v("Bool", True),
        })
        bind(item["fields"]["data_model#6220"], controls[name])
        slider_count[0] += 1
        return item

    def knob(name: str, x: int, y: int, width: int, height: int) -> dict:
        item = copy.deepcopy(knob_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        g.set_existing(item, "title#6241", "", "String")
        g.set_existing(item, "show_value_popup#10569", True, "Bool")
        g.set_existing(item, "tooltip_text#6867", specs[name].tooltip, "String")
        # Size 1 is the small round knob; its caption is a separate label.
        g.set_existing(item, "knob_size#6223", 1, "Byte")
        knob_count[0] += 1
        return layout_item(item, x, y, width, height)

    def popup(name: str, x: int, y: int, width: int, title: str = "") -> dict:
        item = copy.deepcopy(popup_template)
        bind(item["fields"]["data_model#6220"], controls[name])
        g.set_existing(item, "attribute_id#11012", 457, "Int16")
        g.set_existing(item, "title#6241", title, "String")
        # Text label style: PANEL009 rejects icon-only choosers whose items carry
        # no icon resource, and the visited value items must be panel-owned.
        g.set_existing(item, "label_style#6262", 0, "Byte")
        g.set_existing(item, "tooltip_text#6867", specs[name].tooltip, "String")
        popup_count[0] += 1
        return layout_item(item, x, y, width, 3)

    def label(text: str, x: int, y: int, width: int, height: int, small: bool,
              color: int = 6) -> dict:
        item = copy.deepcopy(label_template)
        g.set_existing(item, "text#6219", text, "String")
        g.set_existing(item, "color#6520", color, "Int16")
        if small:
            g.field(item, "font#7188", SMALL_FONT, "Byte")
        return layout_item(item, x, y, width, height)

    foreground = [slider(*entry) for entry in WEIGHT_LAYOUT]
    foreground += [label(text, x, y, width, height, small)
                   for _id, text, x, y, width, height, small in CAPTIONS]
    foreground += [knob(name, x, y, width, KNOB_HEIGHT) for name, x, y, width in NUMERIC_LAYOUT]
    foreground += [
        popup(name, x, y, width) for name, x, y, width in CHOICE_LAYOUT
    ]
    regenerate = obj(1880, "trigger_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(*REGENERATE_RECT)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", REGENERATE_TOOLTIP),
        "data_model#6220": v("ObjectRef", 0),
        "title#6241": v("String", ""),
        "style#6694": v("Int32", 0),
    })
    bind(regenerate["fields"]["data_model#6220"], trigger)
    regenerate_icon = obj(1719, "image_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(*REGENERATE_RECT)),
        "is_visible#6309": v("Bool", True),
        "svg_data#6259": v("String", DICE_ICON_SVG),
        "horizontal_alignment#6400": v("Byte", 1), "vertical_alignment#6401": v("Byte", 1),
        "scale#6767": v("Double", 1.0), "opacity#6768": v("Double", 1.0),
    })
    foreground += [regenerate, regenerate_icon]
    assert slider_count[0] == len(WEIGHT_LAYOUT)
    assert knob_count[0] == len(NUMERIC_LAYOUT)
    assert popup_count[0] == len(CHOICE_LAYOUT)
    hit_items: list[dict] = []

    for item in hit_items + [surface] + foreground:
        settings = item["fields"]["layout_settings#6226"]["value"]["fields"]
        values = {key.split("#")[0]: entry["value"] for key, entry in settings.items()}
        assert 0 <= values["x"] and values["x"] + values["width"] <= WIDTH, values
        assert 0 <= values["y"] and values["y"] + values["height"] <= HEIGHT, values

    g.field(grid, "layout_settings#6226", None, "NullObject")
    g.field(grid, "items#6221", [{"Object": item} for item in hit_items + [surface] + foreground])
    g.field(grid, "brightness#6245", 0)
    g.field(panel, "root_item#6212", grid, "Object")
    g.field(panel, "width#6232", WIDTH)
    g.field(panel, "height#6233", HEIGHT)
    g.field(panel, "name#6211", "Main")
    g.field(panel, "expressions#6277", [], "ObjectList")
    g.field(body, "panels#6213", [{"Object": panel}])
    for key in ("inspector_panel#9820", "context_menu_panel#6834", "header_area_panel#6417",
                "maximized_panel#7549", "synth_display_panel#10713",
                "synth_overview_panel#10727", "mixer_eq_panel#10992"):
        body["fields"][key] = v("NullObject")
    g.set_existing(body, "prevent_sleep#14608", True, "Bool")
    g.set_existing(body, "device_type#391", 1, "Byte")
    g.set_existing(body, "suggest_for_note_input#4846", True, "Bool")
    g.set_existing(body, "suggest_for_audio_input#4847", False, "Bool")
    g.set_existing(body, "device_revision#13647", REVISION, "Byte")

    metadata = d["metadata"]["fields"]
    for key in ("device_name", "preset_name"):
        metadata[key] = v("String", NAME)
    for key in ("device_id", "device_uuid"):
        metadata[key]["value"] = UUID
    for key in ("creator",):
        if key in metadata:
            metadata[key]["value"] = CREATOR
    metadata["device_description"]["value"] = DESCRIPTION
    metadata["device_category"]["value"] = CATEGORY
    metadata["device_type"]["value"] = "note_to_note"
    metadata["revision_no"]["value"] = REVISION
    metadata["revision_id"]["value"] = hashlib.sha1(f"{UUID}:{REVISION}".encode("ascii")).hexdigest()
    metadata["tags"]["value"] = "note generator melody scale probability sequencer"
    for key, data in (
        ("device_UUID#385", UUID), ("device_name#386", NAME), ("creator#387", CREATOR),
        ("description#2057", DESCRIPTION), ("category#390", CATEGORY),
        ("keywords#389", "note generator melody scale probability sequencer"),
    ):
        g.set_existing(body, key, data, "String")

    # Assemble the final object list, then remap every direct reference. The
    # control atoms precede the generated core so that every one of the core's
    # port connections references an earlier object, matching the reviewed
    # builder invariant. The note proxy keeps its forward reference, exactly as
    # factory note devices serialize their own core reference.
    children = [transport, trigger, *controls.values(), core, drawing]
    body["fields"]["child_components#173"]["value"] = [{"Object": item} for item in children]
    note_input_slot = {"ObjectRef": 0}
    body["fields"]["proxy_in_ports#177"]["value"] = [{"Object": audio_out}, note_input_slot]
    body["fields"]["proxy_out_ports#178"]["value"] = [{"Object": note_out}]

    current = list(h.iter_owned_objects(body))
    current_ids = {id(item): index for index, item in enumerate(current, 1)}
    old_to_new = {old_ids[id(item)]: current_ids[id(item)] for item in current if id(item) in old_ids}
    for item in current:
        h.update_direct_refs(item, lambda reference: old_to_new.get(reference, 0))
    for wrapper, target in bindings:
        wrapper["value"] = current_ids[id(target)]
    note_input_slot["ObjectRef"] = current_ids[id(note_input)]
    # The note output proxy must read the generator's NoteEvent output.
    note_out_connection = note_out["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][0]
    g.field(note_out_connection["Object"], "source_component#248", current_ids[id(core)], "ObjectRef")
    g.field(note_out_connection["Object"], "outport_index#249", 2, "Byte")
    return d


def validate(document: dict, binary: bytes, shader: str) -> dict:
    objects = list(h.iter_owned_objects(document["body"]))
    for index, item in enumerate(objects, 1):
        for reference in h.direct_refs(item):
            assert 1 <= reference <= len(objects), (index, reference)
        # Proxy port lists are host-owned root slots. Factory documents use
        # forward references there, so only graph connections must point back.
        if item["class_id"] == 105:
            source = item["fields"]["source_component#248"]
            assert source["type"] != "ObjectRef" or source["value"] < index, (index, source)
    text = json.dumps(document)
    for forbidden in ("Quantize", "1c116b76-2b07-4b16-bf2a-ed5f0bdcc661", "TIMEBASE",
                      "FORGIVENESS", "Caviio", "GLUE_", "glue comp", "glyph37",
                      "48f19fd1-d95f-57d0-9cd1-2fcc742d21ca"):
        assert forbidden not in text, forbidden
    assert document["metadata"]["fields"]["device_uuid"]["value"] == UUID
    assert document["metadata"]["fields"]["device_type"]["value"] == "note_to_note"
    # Exactly one Nitro core: see the note at SOURCE.
    assert sum(item["class_id"] == 1721 for item in objects) == 1
    assert sum(item["class_id"] == 239 for item in objects) == 1
    assert sum(item["class_id"] == 1880 for item in objects) == 1
    assert sum(item["class_id"] == 5512 for item in objects) == 1
    assert sum(item["class_id"] == 5517 for item in objects) == 1
    assert sum(item["class_id"] == 61 for item in objects) == 2
    assert sum(item["class_id"] == 50 for item in objects) == 1
    assert sum(item["class_id"] == 154 for item in objects) == 2
    assert sum(item["class_id"] == 1839 for item in objects) == 1
    # One note port reads the generator; the other belongs to the retained
    # note passthrough entry of the reviewed shell.
    core = next(item for item in objects if item["class_id"] == 1721)
    recovered = bytes(core["fields"]["code_storage#10421"]["value"])[1:]
    assert recovered == binary
    assert serialize_nitrobin(decompile_nitrobin(recovered)) == recovered
    _, ports = compiled_ports(binary)
    assert len(core["fields"]["nitro_inputs#15756"]["value"]) == len(ports[True]) == len(PORT_NAMES)
    assert len(core["fields"]["nitro_outputs#15757"]["value"]) == len(ports[False]) == 3
    proxy = next(item for item in objects if item["class_id"] == 50)
    connection = proxy["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][0]["Object"]["fields"]
    assert objects[connection["source_component#248"]["value"] - 1] is core
    assert connection["outport_index#249"]["value"] == 2
    outputs = [port["Object"] for port in core["fields"]["nitro_outputs#15757"]["value"]]
    assert outputs[2]["fields"]["kind#8561"]["value"] == 2
    core_connections = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    assert len(core_connections) == len(PORT_NAMES)
    for name, index in (
        ("beat_time", TRANSPORT_BEATS), ("beats_per_frame", TRANSPORT_BEATS_PER_FRAME),
        ("bar_length", TRANSPORT_BAR_LENGTH), ("is_playing", TRANSPORT_PLAYING),
        ("ksig_hash", TRANSPORT_KSIG_HASH),
    ):
        entry = core_connections[PORT_NAMES.index(name)]["Object"]["fields"]
        assert entry["outport_index#249"]["value"] == index, name
        source = objects[entry["source_component#248"]["value"] - 1]
        assert source["class_id"] == 1839, name
    drawing = next(item for item in objects if item["class_id"] == 5512)
    assert drawing["fields"]["#16316"]["value"] == shader
    drawing_connections = drawing["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    assert len(drawing_connections) == 9, len(drawing_connections)
    for output_index, entry in enumerate(drawing_connections[:2]):
        fields = entry["Object"]["fields"]
        assert objects[fields["source_component#248"]["value"] - 1] is core
        assert fields["outport_index#249"]["value"] == output_index, entry
    assert all(entry["Object"]["fields"]["source_component#248"]["type"] == "NullObject"
               for entry in drawing_connections[2:])
    identifiers = {
        item["fields"]["preset_identifier#701"]["value"] for item in objects
        if item["class_id"] in (180, 289) and "preset_identifier#701" in item["fields"]
    }
    assert identifiers == {spec.identifier for spec in ALL_SPECS}
    panel = document["body"]["fields"]["panels#6213"]["value"][0]["Object"]
    assert panel["fields"]["width#6232"]["value"] == WIDTH
    assert panel["fields"]["height#6233"]["value"] == HEIGHT
    return {
        "objects": len(objects),
        "parameters": len(ALL_SPECS),
        "nitro_inputs": len(ports[True]),
        "nitro_outputs": len(ports[False]),
        "panel": [WIDTH, HEIGHT],
        "sliders": len(WEIGHT_LAYOUT),
        "knobs": len(NUMERIC_LAYOUT),
        "popups": len(CHOICE_LAYOUT),
    }


def build_candidate(output: Path | None = None, *, compiler_inputs: Path) -> dict:
    output = output or HERE / "build/direct"
    output.mkdir(parents=True, exist_ok=True)
    compiler = load(ROOT / "scripts/compiler_profiles.py", "prism_compiler_profiles")
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    parser, _ = compiler.document_parser(inputs, profile)
    source_binary = output / "prism_core.nitrobin"
    compiler_evidence = compiler.compile_source(SOURCE, source_binary, compiler_inputs)
    binary = source_binary.read_bytes()
    assert serialize_nitrobin(decompile_nitrobin(binary)) == binary
    donor = source_shell.note_effect()
    surface_document = donor
    shader = shader_source()
    transformed = transform(donor, surface_document, binary, shader)
    report = validate(transformed, binary, shader)
    assert transformed == transform(donor, surface_document, binary, shader)
    json_path = output / "prism.json"
    artifact = output / "Prism.bwdevice"
    json_path.write_text(json.dumps(transformed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    h.run([str(parser), "from-json", str(json_path), str(artifact)])
    h.run([str(parser), "roundtrip", str(artifact)])
    recovered = json.loads(h.run([str(parser), "to-json", str(artifact)]).stdout)
    validate(recovered, binary, shader)
    report.update({
        "schema": 1, "name": NAME, "uuid": UUID, "status": "offline-verified",
        "artifact": str(artifact), "artifact_sha256": h.digest_file(artifact),
        "source_sha256": h.digest_file(SOURCE),
        "target": f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
        "compiler_evidence": compiler_evidence,
        "host_verification": "not-live-tested",
        "surface": "Note FX (note_to_note), no audio input, one NoteEvent output",
    })
    (output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="folder for the artifact and intermediate files; default writes only the artifact to the manifest path")
    arguments = parser.parse_args()
    if arguments.out:
        print(json.dumps(build_candidate(arguments.out, compiler_inputs=arguments.compiler_inputs), indent=2))
        return 0
    from devices.common.standard_output import build_to_manifest
    print(json.dumps(build_to_manifest(HERE, build_candidate, arguments.compiler_inputs), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

