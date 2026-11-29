"""Build the Orbit V1 hybrid Bitwig device from the reviewed 6.1 Audio FX shell."""
from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

from bitwig_nitro import decompile_nitrobin, serialize_nitrobin
from devices.common import source_shell

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


from devices.common import panel_helpers as lab  # noqa: E402
h = lab.helpers
v, obj, field = lab.value, lab.obj, lab.field

NAME = "Orbit"
UUID = "3cc5e900-3141-5709-9c75-d1af75cb9119"
DESCRIPTION = "Bitwig-native modal and string resonator with Odd/Even stereo outputs"
WIDTH, HEIGHT = 128, 53
SOURCE = ROOT / "components/orbit/orbit_v1.nitro"
REFERENCE_ROOT = Path(r"F:\GitHub\3rdParty\Mutable-Instruments-Eurorack")
RINGS_COMMIT = "08460a69a7e1f7a81c5a2abcc7189c9a6b7208d4"
STMLIB_COMMIT = "e3bd7c9cc00e4364166f9905c0509b6ffd0535ec"
RESOURCES_SHA256 = "8520ad2ad382a601f0a5e2383d689848411b688faab05ad98c2cf435cb783c88"


@dataclass(frozen=True)
class DecimalSpec:
    name: str
    identifier: str
    minimum: float
    maximum: float
    default: float
    digits: int


@dataclass(frozen=True)
class ChoiceSpec:
    name: str
    identifier: str
    items: tuple[str, ...]
    default: int = 0


DECIMALS = (
    DecimalSpec("Frequency", "FREQUENCY", 12.0, 72.0, 48.0, 2),
    DecimalSpec("Structure", "STRUCTURE", 0.0, 1.0, 0.25, 3),
    DecimalSpec("Brightness", "BRIGHTNESS", 0.0, 1.0, 0.5, 3),
    DecimalSpec("Damping", "DAMPING", 0.0, 1.0, 0.5, 3),
    DecimalSpec("Position", "POSITION", 0.0, 1.0, 0.5, 3),
)
CHOICES = (
    ChoiceSpec("Model", "MODEL", ("Modal", "Sympathetic Strings", "Nonlinear String")),
    ChoiceSpec("Polyphony", "POLYPHONY", ("1", "2", "4")),
)
CONTROL_PORTS = (
    ("frequency_note", "Frequency"),
    ("structure", "Structure"),
    ("brightness", "Brightness"),
    ("damping", "Damping"),
    ("position", "Position"),
    ("model", "Model"),
    ("polyphony", "Polyphony"),
)


def set_existing(target: dict, key: str, data, kind: str | None = None) -> None:
    if key in target["fields"] and kind is None:
        target["fields"][key]["value"] = data
    else:
        target["fields"][key] = v(kind or "String", data)


def configure_decimal(template: dict, spec: DecimalSpec) -> dict:
    atom = copy.deepcopy(template)
    for key, data in (("name#374", spec.name), ("short_name#821", spec.name),
                      ("preset_identifier#701", spec.identifier), ("value#712", spec.default)):
        set_existing(atom, key, data, "Double" if key == "value#712" else "String")
    set_existing(atom, "allow_automation#7489", True, "Bool")
    set_existing(atom, "allow_modulation#7490", True, "Bool")
    set_existing(atom["fields"]["settings#6194"]["value"], "inport_connections#614", [], "ObjectList")
    value_type = atom["fields"]["value_type#702"]["value"]
    for key, data in (("min#292", spec.minimum), ("max#293", spec.maximum),
                      ("default_value#891", spec.default), ("pixel_step_size#1988", -1.0)):
        set_existing(value_type, key, float(data), "Double")
    set_existing(value_type, "domain#294", 0, "Byte")
    set_existing(value_type, "engine_domain#295", 0, "Byte")
    set_existing(value_type, "value_origin#3014", 0, "Byte")
    set_existing(value_type, "unit#296", 0, "Byte")
    set_existing(value_type, "#297", spec.digits, "Byte")
    set_existing(value_type, "parameter_smoothing#4433", False, "Bool")
    set_existing(value_type, "allow_automation_curves#4434", True, "Bool")
    return atom


def configure_choice(template: dict, spec: ChoiceSpec) -> dict:
    atom = copy.deepcopy(template)
    for key, data in (("name#374", spec.name), ("short_name#821", spec.name),
                      ("preset_identifier#701", spec.identifier)):
        set_existing(atom, key, data, "String")
    set_existing(atom, "value#457", spec.default, "Byte")
    set_existing(atom, "allow_automation#7489", True, "Bool")
    set_existing(atom, "allow_modulation#7490", True, "Bool")
    set_existing(atom["fields"]["settings#6194"]["value"], "inport_connections#614", [], "ObjectList")
    value_type = atom["fields"]["value_type#702"]["value"]
    set_existing(value_type, "default_value#6958", spec.default, "Byte")
    item_template = copy.deepcopy(value_type["fields"]["items#393"]["value"][0]["Object"])
    items = []
    for index, label in enumerate(spec.items):
        item = copy.deepcopy(item_template)
        set_existing(item, "id#650", index, "Byte")
        set_existing(item, "name#651", label, "String")
        set_existing(item, "icon#9823", "", "String")
        set_existing(item, "description#9824", "", "String")
        items.append({"Object": item})
    set_existing(value_type, "items#393", items, "ObjectList")
    return atom


def compiled_ports(binary: bytes) -> tuple[str, dict[bool, list[dict]]]:
    ast = decompile_nitrobin(binary)
    component = next(item for item in ast.children[0] if item.kind == "ComponentDeclaration")
    ports: dict[bool, list[dict]] = {True: [], False: []}
    for declaration in component.children[1]:
        if declaration.kind != "PortDeclaration":
            continue
        port_type, name = declaration.children[:2]
        is_input = port_type.kind.startswith("Input")
        kind = {"Audio": 1, "Event": 2, "Value": 3}[
            port_type.kind.removeprefix("Input").removeprefix("Output").removesuffix("PortType")]
        data_type = port_type.children[0]
        channels = 2 if data_type is None else 1
        if data_type is not None and data_type.kind == "VectorType":
            scalar, length = data_type.children
            channels, data_type = length.children[1], scalar
        scalar = "Float32Type" if data_type is None else data_type.kind
        event_type = {"Float32Type": "f32", "VoidType": "void"}.get(scalar, "") if kind == 2 else ""
        ports[is_input].append({
            "name#8557": name,
            "channel_count#8559": channels,
            "index#8560": len(ports[is_input]),
            "kind#8561": kind,
            "is_input#8562": is_input,
            "is_double_precision#10071": False,
            "event_size#8565": 4 if event_type == "f32" else 0,
            "event_type#8566": event_type,
        })
    return component.children[0], ports


def configure_nitro(component: dict, binary: bytes, templates: list[dict]) -> str:
    name, ports = compiled_ports(binary)
    field(component, "code_storage#10421", list(b"\0" + binary))
    field(component, "is_code_storage_binary_ast#14616", True)
    field(component, "use_code_path#11360", False)
    field(component, "code_path#11357", "")
    for is_input, key in ((True, "nitro_inputs#15756"), (False, "nitro_outputs#15757")):
        entries = []
        for specification in ports[is_input]:
            candidates = [item for item in templates
                          if item["fields"]["kind#8561"]["value"] == specification["kind#8561"]]
            exact = [item for item in candidates
                     if item["fields"]["channel_count#8559"]["value"] == specification["channel_count#8559"]]
            if exact:
                candidates = exact
            if not candidates and specification["kind#8561"] == 2:
                candidates = templates
            if not candidates:
                raise AssertionError(f"no reviewed port template for {name}:{specification}")
            port = copy.deepcopy(candidates[0])
            for field_name, expected in specification.items():
                field(port, field_name, expected)
            entries.append({"Object": port})
        field(component, key, entries)
    return name


def label(text: str, x: int, y: int, width: int, color: int = 6, height: int = 4) -> dict:
    return obj(1683, "label_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(x, y, width, height)),
        "text#6219": v("String", text),
        "color#6520": v("Int16", color),
        "horizontal_alignment#6400": v("Byte", 1),
        "vertical_alignment#6401": v("Byte", 1),
    })


def verify_reference() -> dict:
    if not REFERENCE_ROOT.is_dir():
        raise FileNotFoundError(f"pinned Rings checkout missing: {REFERENCE_ROOT}")
    def git(*arguments: str, cwd: Path = REFERENCE_ROOT) -> str:
        result = subprocess.run(["git", "-C", str(cwd), *arguments], check=True,
                                capture_output=True, text=True)
        return result.stdout.strip()
    rings_commit = git("rev-parse", "HEAD")
    stmlib_commit = git("rev-parse", "HEAD", cwd=REFERENCE_ROOT / "stmlib")
    if rings_commit != RINGS_COMMIT or stmlib_commit != STMLIB_COMMIT:
        raise AssertionError({"rings": rings_commit, "stmlib": stmlib_commit})
    resources = REFERENCE_ROOT / "rings/resources.cc"
    h.require_hash(resources, RESOURCES_SHA256, "Rings lookup tables")
    return {"rings_commit": rings_commit, "stmlib_commit": stmlib_commit,
            "resources_sha256": h.digest_file(resources)}


def transform(shell: dict, binaries: dict[str, bytes], shader: str) -> dict:
    result = copy.deepcopy(shell)
    body = result["body"]
    original_objects = list(h.iter_owned_objects(body))
    input_atom = next(item for item in original_objects if item["class_id"] == 2000)
    compensation = next(item for item in original_objects if item["class_id"] == 1371)
    decimal_template = next(item for item in original_objects if item["class_id"] == 289)
    choice_template = next(item for item in original_objects if item["class_id"] == 180)
    core_template = next(item for item in original_objects if item["class_id"] == 1721)
    drawing_template = next(item for item in original_objects if item["class_id"] == 5512)
    surface_template = next(item for item in original_objects if item["class_id"] == 5517)
    knob_template = next(item for item in original_objects if item["class_id"] == 1687)
    panel = next(item for item in original_objects if item["class_id"] == 1680)
    grid = next(item for item in original_objects if item["class_id"] == 1681)
    old_ids = {id(item): index for index, item in enumerate(original_objects, 1)}
    templates = []
    for item in original_objects:
        if item["class_id"] == 1721:
            for key in ("nitro_inputs#15756", "nitro_outputs#15757"):
                templates.extend(entry["Object"] for entry in item["fields"][key]["value"])

    typed_bindings: list[tuple[dict, dict]] = []
    list_bindings: list[tuple[dict, dict]] = []

    def bind(wrapper: dict, target: dict) -> None:
        wrapper.clear()
        wrapper.update(v("ObjectRef", 0))
        typed_bindings.append((wrapper, target))

    def connected(source: dict | None = None, port: int = 0) -> dict:
        connection = lab.connection()
        if source is not None:
            bind(connection["Object"]["fields"]["source_component#248"], source)
            connection["Object"]["fields"]["outport_index#249"]["value"] = port
        return connection

    input_proxy = next(item for item in h.iter_owned_objects(input_atom) if item["class_id"] == 154)
    note_proxy = copy.deepcopy(body["fields"]["proxy_in_ports#177"]["value"][1]["Object"])
    compensation_connections = compensation["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    bind(compensation_connections[0]["Object"]["fields"]["source_component#248"], input_proxy)

    controls = {spec.name: configure_decimal(decimal_template, spec) for spec in DECIMALS}
    controls.update({spec.name: configure_choice(choice_template, spec) for spec in CHOICES})

    trigger_settings = copy.deepcopy(decimal_template["fields"]["settings#6194"]["value"])
    strike = obj(239, "trigger_atom", {
        "settings#6194": v("Object", trigger_settings),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "STRIKE"),
        "name#374": v("String", "Strike"),
        "short_name#821": v("String", "Strike"),
    })
    lab.connections(strike, [])
    counter = copy.deepcopy(core_template)
    assert configure_nitro(counter, binaries["trigger_counter"], templates) == "orbit_trigger_counter"
    lab.connections(counter, [connected(strike)])

    state = copy.deepcopy(core_template)
    assert configure_nitro(state, binaries["panel_state"], templates) == "orbit_panel_state"
    lab.connections(state, [connected(controls[name]) for _, name in CONTROL_PORTS] + [connected(counter)])

    core = copy.deepcopy(core_template)
    assert configure_nitro(core, binaries["orbit"], templates) == "orbit_v1"
    lab.connections(core, [connected(compensation)] +
                    [connected(controls[name]) for _, name in CONTROL_PORTS] + [connected(counter)])

    drawing = copy.deepcopy(drawing_template)
    field(drawing, "#16316", shader)
    field(drawing, "preset_identifier#701", "ORBIT_DRAWING")
    field(drawing, "prevent_parent_from_sleeping#11002", False)
    lab.connections(drawing, [connected(state, 0), connected(state, 1)] + [connected() for _ in range(7)])
    surface = copy.deepcopy(surface_template)
    bind(surface["fields"]["data_model#6220"], drawing)
    lab.layout(surface, 0, 0, WIDTH, HEIGHT)

    knobs = []
    for name, size, rectangle in (
        ("Frequency", 3, (5, 10, 25, 18)), ("Structure", 3, (32, 10, 25, 18)),
        ("Brightness", 2, (63, 13, 19, 15)), ("Damping", 2, (84, 13, 19, 15)),
        ("Position", 2, (105, 13, 19, 15)),
    ):
        knob = copy.deepcopy(knob_template)
        bind(knob["fields"]["data_model#6220"], controls[name])
        lab.layout(knob, *rectangle)
        field(knob, "title#6241", "")
        field(knob, "tooltip_text#6867", name)
        # Bind the decimal value explicitly; never rely on donor attribute defaults.
        field(knob, "attribute_id#11012", 712, "Int16")
        field(knob, "knob_size#6223", size, "Byte")
        field(knob, "knob_style#7055", 3, "Byte")
        field(knob, "label_color#7056", 6, "Int16")
        field(knob, "pie_color#7057", 6, "Byte")
        field(knob, "show_value_popup#10569", True)
        knobs.append(knob)

    def selector(name: str, x: int, width: int) -> dict:
        item = obj(1712, "indexed_buttons_panel_item", {
            "layout_settings#6226": v("Object", lab.grid_layout(x, 41, width, 7)),
            "is_visible#6309": v("Bool", True),
            "is_enabled#6310": v("Bool", True),
            "tooltip_text#6867": v("String", name),
            "data_model#6220": v("ObjectRef", 0),
            "attribute_id#11012": v("Int16", 457),
            "is_horizontal#6255": v("Bool", True),
            "break_count#6256": v("Byte", 0),
            "button_style#7548": v("Byte", 0),
            "label_style#6257": v("Byte", 0),
            "color#10143": v("Int16", 6),
        })
        bind(item["fields"]["data_model#6220"], controls[name])
        return item

    selectors = [selector("Model", 4, 78), selector("Polyphony", 85, 18)]
    strike_item = obj(1880, "trigger_panel_item", {
        "layout_settings#6226": v("Object", lab.grid_layout(107, 40, 17, 9)),
        "is_visible#6309": v("Bool", True),
        "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", "Rotate voice and excite the resonator"),
        "data_model#6220": v("ObjectRef", 0),
        "title#6241": v("String", "STRIKE"),
        "style#6694": v("Int32", 0),
    })
    bind(strike_item["fields"]["data_model#6220"], strike)
    foreground = [
        label("ORBIT", 3, 2, 19), label("RESONATOR", 22, 2, 28, 6),
        label("FREQUENCY", 5, 28, 25), label("STRUCTURE", 32, 28, 25),
        label("BRIGHTNESS", 62, 28, 21), label("DAMPING", 84, 28, 19), label("POSITION", 105, 28, 19),
        label("MODEL", 4, 35, 16), label("VOICES", 85, 35, 18),
    ]
    field(grid, "layout_settings#6226", None, "NullObject")
    field(grid, "items#6221", [{"Object": item} for item in
                               [surface, *knobs, *selectors, strike_item, *foreground]])
    field(grid, "brightness#6245", 0)
    field(panel, "width#6232", WIDTH)
    field(panel, "height#6233", HEIGHT)
    field(panel, "name#6211", "Main")
    field(panel, "root_item#6212", grid, "Object")
    field(panel, "expressions#6277", [])
    body["fields"]["panels#6213"] = v("ObjectList", [{"Object": panel}])
    for key in ("inspector_panel#9820", "context_menu_panel#6834", "header_area_panel#6417",
                "maximized_panel#7549", "synth_display_panel#10713", "synth_overview_panel#10727",
                "mixer_eq_panel#10992"):
        body["fields"][key] = v("NullObject")
    body["fields"]["prevent_sleep#14608"] = v("Bool", False)

    body["fields"]["child_components#173"] = v("ObjectList", [
        {"Object": item} for item in (
            input_atom, compensation, *controls.values(), strike, counter, state, core, drawing
        )
    ])
    proxy_entry = {"ObjectRef": 0}
    list_bindings.append((proxy_entry, input_proxy))
    body["fields"]["proxy_in_ports#177"] = v("ObjectList", [proxy_entry, {"Object": note_proxy}])
    output_proxy = body["fields"]["proxy_out_ports#178"]["value"][0]["Object"]
    lab.connections(output_proxy, [connected(core)])

    metadata = result["metadata"]["fields"]
    for key in ("device_name", "preset_name"):
        metadata[key] = v("String", NAME)
    for key in ("device_id", "device_uuid"):
        metadata[key]["value"] = UUID
    for key in ("creator", "device_creator"):
        metadata[key]["value"] = "Polarity"
    metadata["device_description"]["value"] = DESCRIPTION
    metadata["tags"]["value"] = "resonator modal string physical modelling odd even"
    for key, value in (("device_UUID#385", UUID), ("device_name#386", NAME),
                       ("creator#387", "Polarity"), ("description#2057", DESCRIPTION),
                       ("keywords#389", "resonator modal string physical modelling odd even"),
                       ("category#390", "Audio FX")):
        field(body, key, value)

    objects = list(h.iter_owned_objects(body))
    identities = {id(item): index for index, item in enumerate(objects, 1)}
    remap = {old_id: identities[id(item)] for old_id, item in enumerate(original_objects, 1)
             if id(item) in identities}
    for item in objects:
        h.update_direct_refs(item, lambda reference: remap.get(reference, reference))
    for wrapper, target in typed_bindings:
        wrapper["value"] = identities[id(target)]
    for wrapper, target in list_bindings:
        wrapper["ObjectRef"] = identities[id(target)]
    return result


def validate(document: dict, binaries: dict[str, bytes], shader: str) -> dict:
    objects = list(h.iter_owned_objects(document["body"]))
    validate_native_controls(document)
    for index, item in enumerate(objects, 1):
        for reference in h.direct_refs(item):
            if not 1 <= reference <= len(objects):
                raise AssertionError((index, reference))
            if item["class_id"] == 105 and reference >= index:
                raise AssertionError((index, reference))
    text = json.dumps(document)
    for forbidden in ("Caviio", "GLUE_", "glue comp", "glyph37",
                      "48f19fd1-d95f-57d0-9cd1-2fcc742d21ca", "Mutable Instruments", "Rings"):
        if forbidden in text:
            raise AssertionError(f"donor or excluded identity survived: {forbidden}")
    cores = [item for item in objects if item["class_id"] == 1721]
    embedded = [bytes(item["fields"]["code_storage#10421"]["value"])[1:] for item in cores]
    if any(embedded.count(binary) != 1 for binary in binaries.values()):
        raise AssertionError("embedded Nitro component counts changed")
    identifiers = {item["fields"]["preset_identifier#701"]["value"] for item in objects
                   if item["class_id"] in (180, 289)
                   and item["fields"].get("preset_identifier#701", {}).get("value")}
    expected = {spec.identifier for spec in DECIMALS} | {spec.identifier for spec in CHOICES}
    if identifiers != expected:
        raise AssertionError((identifiers, expected))
    if sum(item["class_id"] == 239 for item in objects) != 1 or sum(item["class_id"] == 1880 for item in objects) != 1:
        raise AssertionError("Strike trigger contract changed")
    if sum(item["class_id"] == 5512 for item in objects) != 1 or sum(item["class_id"] == 5517 for item in objects) != 1:
        raise AssertionError("panel drawing contract changed")
    drawing = next(item for item in objects if item["class_id"] == 5512)
    if drawing["fields"]["#16316"]["value"] != shader:
        raise AssertionError("panel shader changed")
    panel = next(item for item in objects if item["class_id"] == 1680)
    if [panel["fields"][key]["value"] for key in ("width#6232", "height#6233")] != [WIDTH, HEIGHT]:
        raise AssertionError("panel dimensions changed")
    orbit_core = next(item for item in cores
                      if bytes(item["fields"]["code_storage#10421"]["value"])[1:] == binaries["orbit"])
    connections = orbit_core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
    source = connections[0]["Object"]["fields"]["source_component#248"]["value"]
    if objects[source - 1]["class_id"] != 1371:
        raise AssertionError("audio input does not use the reviewed compensation atom")
    return {"objects": len(objects), "parameters": 7, "triggers": 1,
            "nitro_components": 3, "panel": [WIDTH, HEIGHT]}


def validate_native_controls(document: dict) -> None:
    """Require one real, explicitly bound widget per persistent parameter."""
    objects = list(h.iter_owned_objects(document["body"]))
    widgets = [item for item in objects if item["class_id"] in (1687, 1712)]
    assert len(widgets) == 7, "expected five knobs and two indexed selectors"
    bindings = set()
    for item in widgets:
        fields = item["fields"]
        target = objects[fields["data_model#6220"]["value"] - 1]
        is_knob = item["class_id"] == 1687
        assert target["class_id"] == (289 if is_knob else 180)
        assert fields["attribute_id#11012"] == v("Int16", 712 if is_knob else 457)
        identifier = target["fields"]["preset_identifier#701"]["value"]
        assert identifier not in bindings, "duplicate native parameter widget"
        bindings.add(identifier)
        assert fields["is_visible#6309"]["value"] and fields["is_enabled#6310"]["value"]
        if is_knob:
            assert fields["knob_size#6223"]["value"] == (3 if identifier in ("FREQUENCY", "STRUCTURE") else 2)
    assert bindings == {spec.identifier for spec in (*DECIMALS, *CHOICES)}


def build_candidate(output: Path | None = None, *, compiler_inputs: Path) -> dict:
    output = output or HERE / "build/direct"
    output.mkdir(parents=True, exist_ok=True)
    compiler = load(ROOT / "scripts/compiler_profiles.py", "orbit_compiler_profiles")
    inputs, profile = compiler.validate_inputs(compiler_inputs)
    parser, _ = compiler.document_parser(inputs, profile)
    # The upstream oracle is a separate research check, not a build input.
    reference = {"rings_commit_expected": RINGS_COMMIT,
                 "stmlib_commit_expected": STMLIB_COMMIT,
                 "resources_sha256_expected": RESOURCES_SHA256,
                 "oracle_verified_for_this_build": False}
    sources = {
        "orbit": SOURCE,
        "panel_state": HERE / "panel_state.nitro",
        "trigger_counter": HERE / "trigger_counter.nitro",
    }
    binaries: dict[str, bytes] = {}
    compiler_evidence = []
    for name, source in sources.items():
        destination = output / f"{name}.nitrobin"
        compiler_evidence.append(compiler.compile_source(source, destination, compiler_inputs))
        binary = destination.read_bytes()
        if serialize_nitrobin(decompile_nitrobin(binary)) != binary:
            raise AssertionError(f"Nitro AST roundtrip changed {name}")
        binaries[name] = binary
    document = source_shell.audio_effect()
    shader = (HERE / "panel.sksl").read_text(encoding="utf-8")
    transformed = transform(document, binaries, shader)
    report = validate(transformed, binaries, shader)
    if transformed != transform(document, binaries, shader):
        raise AssertionError("Orbit transform is not deterministic")
    json_path = output / "orbit.json"
    artifact = output / "Orbit.bwdevice"
    json_path.write_text(json.dumps(transformed, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    h.run([str(parser), "from-json", str(json_path), str(artifact)])
    h.run([str(parser), "roundtrip", str(artifact)])
    recovered = json.loads(h.run([str(parser), "to-json", str(artifact)]).stdout)
    validate(recovered, binaries, shader)
    report.update({
        "schema": 1,
        "name": NAME,
        "uuid": UUID,
        "status": "offline-verified",
        "artifact": str(artifact),
        "artifact_sha256": h.digest_file(artifact),
        "source_sha256": h.digest_file(SOURCE),
        "target": f"Bitwig {profile['version']} {profile['platform']} (offline candidate)",
        "compiler_evidence": compiler_evidence,
        "host_verification": "not-live-tested",
        "reference": reference,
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
