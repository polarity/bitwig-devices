#!/usr/bin/env python3
"""Build the Halftime legacy Bitwig device from a reviewed local template."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from devices.common.legacy_document import (
    LegacyDocument,
    maximum_object_id,
    objects_by_class,
    parse_legacy_document,
    serialize_legacy_document,
    validate_object_references,
    walk_objects,
    walk_values,
)

DEVICES_DIR = Path(__file__).resolve().parents[1]
if str(DEVICES_DIR) not in sys.path:
    sys.path.insert(0, str(DEVICES_DIR))

from common.legacy_device_graph import (  # noqa: E402
    ObjectIds,
    component_settings,
    connection,
    nitro_port_info,
    one_object,
    renumber_objects_in_stream_order,
)


ARCHIVE_NAME = "Caviio-20260830T211236Z-1-001.zip"
ARCHIVE_SHA256 = "0b0a6e26d8fedfbb49371fc5a2e712157da36e9ae5c7d6dae02f62e2af1cd036"
TEMPLATE_MEMBER = "Caviio/devices/My Devices/DISPERSER.bwdevice"
TEMPLATE_SHA256 = "b58833df75f3235c337fa37bea5533694f11b1e7087af7545a5488b592446fb5"
TEMPLATE_UUID = "80c0dc4c-d142-53a7-85ee-b91427819b66"
TEMPLATE_NAME = "DISPERSER"

IDENTITY_SEED = "https://github.com/polarity/bitwig.devices/devices/halftime/v1"
DEVICE_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, IDENTITY_SEED))
DEVICE_NAME = "Halftime"
DEVICE_REVISION = hashlib.sha1(IDENTITY_SEED.encode("utf-8")).hexdigest()
DEVICE_DESCRIPTION = "Tempo-synchronized tape-speed buffer effect"

NITRO_CLASS = "float_common_atoms.nitro_atom(1721)"
CONNECTION_CLASS = "float_core.inport_connection(105)"
DECIMAL_CLASS = "float_core.decimal_value_atom(289)"
TRANSPORT_CLASS = "float_common_atoms.transport_component(1839)"
TRANSPORT_OUTPUTS = (1, 2, 9, 0)
TRANSPORT_GRAPH_OUTPUTS = TRANSPORT_OUTPUTS
NITRO_PORT_INFO_CLASS = "nitro.nitro_port_info(2428)"
NITRO_AUDIO_PORT_KIND = 1
NITRO_VALUE_PORT_KIND = 3
NITRO_COMPRESSED_MASK = 0xFFFFFF
VALUE_ORIGIN_MINIMUM = 0
VALUE_ORIGIN_CENTER = 2
AUTOMATIC_PIXEL_STEP = -1.0


@dataclass(frozen=True)
class ParameterSpec:
    source_name: str
    name: str
    label: str
    tooltip: str
    minimum: float
    maximum: float
    default: float
    step: float
    pixel_step_size: float
    value_origin: int
    digits: int
    smoothing: bool


PARAMETERS = (
    ParameterSpec(
        "Freq",
        "Pitch",
        "ST",
        "Tape-speed pitch offset; -12 ST is half speed, +12 ST is double speed",
        -24.0,
        24.0,
        0.0,
        1.0,
        AUTOMATIC_PIXEL_STEP,
        VALUE_ORIGIN_CENTER,
        0,
        False,
    ),
    ParameterSpec(
        "Amount",
        "Bars",
        "bars",
        "Number of host-synchronized bars captured per buffer",
        1.0,
        5.0,
        1.0,
        1.0,
        AUTOMATIC_PIXEL_STEP,
        VALUE_ORIGIN_MINIMUM,
        0,
        False,
    ),
    ParameterSpec(
        "Pinch",
        "Fade",
        "ms",
        "Equal-power transition time between rolling buffers",
        5.0,
        100.0,
        20.0,
        1.0,
        AUTOMATIC_PIXEL_STEP,
        VALUE_ORIGIN_MINIMUM,
        0,
        True,
    ),
    ParameterSpec(
        "Focus",
        "Mix",
        "%",
        "Equal-power dry/wet mix",
        0.0,
        100.0,
        100.0,
        1.0,
        AUTOMATIC_PIXEL_STEP,
        VALUE_ORIGIN_MINIMUM,
        0,
        True,
    ),
)


def sha256(data: bytes) -> str:
    """Return a lowercase SHA-256 digest for bytes."""
    return hashlib.sha256(data).hexdigest()


def rewrite_metadata(metadata: dict[str, Any], *, source_uuid: str = TEMPLATE_UUID,
                     source_name: str = TEMPLATE_NAME) -> None:
    """Set Halftime identity and Browser-facing metadata."""
    data = metadata["data"]
    if data.get("device_uuid") != source_uuid or data.get("device_name") != source_name:
        raise ValueError("reviewed template metadata identity is missing")
    data.update(
        {
            "creator": "Polarity",
            "device_category": "Audio FX",
            "device_description": DEVICE_DESCRIPTION,
            "device_id": DEVICE_UUID,
            "device_name": DEVICE_NAME,
            "device_uuid": DEVICE_UUID,
            "revision_id": DEVICE_REVISION,
            "revision_no": 1,
            "suggest_for_audio_input": True,
            "suggest_for_note_input": False,
        }
    )


def parameter_objects(contents: dict[str, Any], *, original_names: bool = False) -> dict[str, dict[str, Any]]:
    """Index the four reviewed control atoms by their original names."""
    result: dict[str, dict[str, Any]] = {}
    for item in objects_by_class(contents, DECIMAL_CLASS):
        name = item["data"].get("name(374)")
        if isinstance(name, str):
            result[name] = item
    expected = {spec.name if original_names else spec.source_name for spec in PARAMETERS}
    if set(result) != expected:
        raise ValueError(
            f"template parameter set changed: expected {sorted(expected)}, "
            f"found {sorted(result)}"
        )
    return result


def rewrite_parameters(contents: dict[str, Any], *, original_names: bool = False) -> dict[int, str]:
    """Replace the four inherited controls while retaining their object IDs."""
    controls = parameter_objects(contents, original_names=original_names)
    renamed_ids: dict[int, str] = {}
    for spec in PARAMETERS:
        item = controls[spec.name if original_names else spec.source_name]
        data = item["data"]
        value_type = data["value_type(702)"]["data"]
        data.update(
            {
                "name(374)": spec.name,
                "label(821)": spec.label,
                "tooltip_text(823)": spec.tooltip,
                "preset_identifier(701)": spec.name.upper(),
                "modulations_to_ignore(3826)": "",
                "value(712)": spec.default,
            }
        )
        value_type.update(
            {
                "min(292)": spec.minimum,
                "max(293)": spec.maximum,
                "default_value(891)": spec.default,
                "domain(294)": 0,
                "engine_domain(295)": 0,
                "value_origin(3014)": spec.value_origin,
                "pixel_step_size(1988)": spec.pixel_step_size,
                "unit(296)": 0,
                "decimal_digit_count(297)": spec.digits,
                "parameter_smoothing(4433)": spec.smoothing,
                "allow_automation_curves(4434)": True,
            }
        )
        renamed_ids[item["object_id"]] = spec.name

    for panel in objects_by_class(contents, "float_core.knob_panel_item(1687)"):
        model = panel["data"].get("data_model(6220)")
        if isinstance(model, dict) and model.get("object_ref") in renamed_ids:
            panel["data"]["title(6241)"] = renamed_ids[model["object_ref"]]
    return renamed_ids


def add_transport_inputs(contents: dict[str, Any]) -> int:
    """Append the native double-precision transport and playing connections."""
    nitro = one_object(contents, NITRO_CLASS)
    settings = nitro["data"]["settings(6194)"]["data"]
    connections = settings["inport_connections(614)"]
    if len(connections) != 5:
        raise ValueError(f"expected five inherited Nitro inputs, found {len(connections)}")

    ids = ObjectIds(maximum_object_id(contents) + 1)
    first_connection_id = ids.take()
    transport_id = ids.take()
    transport = {
        "class": TRANSPORT_CLASS,
        "object_id": transport_id,
        "data": {
            "settings(6194)": component_settings(ids, x=392, y=116),
            "use_double_precision_beattime(10070)": True,
        },
    }
    beat_time_connection = {
        "class": CONNECTION_CLASS,
        "object_id": first_connection_id,
        "data": {
            "source_component(248)": transport,
            "outport_index(249)": TRANSPORT_GRAPH_OUTPUTS[0],
            "high_quality(1943)": True,
            "unconnected_value(6443)": 0.0,
        },
    }
    connections.extend(
        [
            beat_time_connection,
            *(connection(ids, {"object_ref": transport_id}, output)
              for output in TRANSPORT_GRAPH_OUTPUTS[1:]),
        ]
    )
    child_components = contents["data"].get("child_components(173)")
    if not isinstance(child_components, list):
        raise ValueError("reviewed template is missing its child component registry")
    child_components.append({"object_ref": transport_id})
    return transport_id


def add_nitro_port_metadata(contents: dict[str, Any], source: str) -> None:
    """Persist the exact 6.1 compiler port contract before graph creation."""
    nitro = one_object(contents, NITRO_CLASS)
    data = nitro["data"]
    if "nitro_inputs(15756)" in data or "nitro_outputs(15757)" in data:
        raise ValueError("reviewed template unexpectedly contains Nitro port metadata")

    ids = ObjectIds(maximum_object_id(contents) + 1)
    input_specs = (
        ("in", 2, NITRO_AUDIO_PORT_KIND, False, 0, ""),
        ("pitch", 1, NITRO_AUDIO_PORT_KIND, False, 0, ""),
        (
            "bars",
            1,
            NITRO_VALUE_PORT_KIND
            if "value_inport i32 bars = 1;" in source
            else NITRO_AUDIO_PORT_KIND,
            False,
            0,
            "",
        ),
        ("fade_ms", 1, NITRO_AUDIO_PORT_KIND, False, 0, ""),
        ("mix", 1, NITRO_AUDIO_PORT_KIND, False, 0, ""),
        ("beat_time", 1, NITRO_AUDIO_PORT_KIND, True, 0, ""),
        ("beat_per_frame", 1, NITRO_AUDIO_PORT_KIND, False, 0, ""),
        ("bar_length", 1, NITRO_AUDIO_PORT_KIND, True, 0, ""),
        ("transport_playing", 1, NITRO_VALUE_PORT_KIND, False, 0, ""),
    )
    data["nitro_inputs(15756)"] = [
        nitro_port_info(
            ids,
            name=name,
            channel_count=channel_count,
            index=index,
            kind=kind,
            is_input=True,
            is_double_precision=is_double_precision,
            event_size=event_size,
            event_type=event_type,
        )
        for index, (name, channel_count, kind, is_double_precision, event_size, event_type)
        in enumerate(input_specs)
    ]
    output_specs = (("out", 2),)
    data["nitro_outputs(15757)"] = [
        nitro_port_info(
            ids,
            name=name,
            channel_count=channel_count,
            index=index,
            kind=NITRO_AUDIO_PORT_KIND,
            is_input=False,
        )
        for index, (name, channel_count) in enumerate(output_specs)
    ]


def rewrite_contents(contents: dict[str, Any], source: str, *,
                     source_uuid: str = TEMPLATE_UUID, source_name: str = TEMPLATE_NAME,
                     original_parameter_names: bool = False) -> tuple[dict[int, str], int]:
    """Rewrite identity, controls, source, and transport wiring."""
    data = contents["data"]
    if data.get("device_UUID(385)") != source_uuid or data.get("device_name(386)") != source_name:
        raise ValueError("reviewed template graph identity is missing")
    data.update(
        {
            "device_UUID(385)": DEVICE_UUID,
            "device_name(386)": DEVICE_NAME,
            "description(2057)": DEVICE_DESCRIPTION,
            "creator(387)": "Polarity",
            "category(390)": "Audio FX",
            "suggest_for_note_input(4846)": False,
            "suggest_for_audio_input(4847)": True,
        }
    )

    controls = rewrite_parameters(contents, original_names=original_parameter_names)
    nitro = one_object(contents, NITRO_CLASS)
    nitro["data"]["code(6264)"] = source
    transport_id = add_transport_inputs(contents)
    add_nitro_port_metadata(contents, source)
    id_mapping = renumber_objects_in_stream_order(contents)
    controls = {id_mapping[object_id]: name for object_id, name in controls.items()}
    return controls, id_mapping[transport_id]


def validate_source(source: str) -> None:
    """Check the public port order and core DSP invariants before embedding."""
    required_in_order = [
        "audio_inport in;",
        "audio_inport f32 pitch;",
        "value_inport i32 bars = 1;"
        if "value_inport i32 bars = 1;" in source
        else "audio_inport f32 bars;",
        "audio_inport f32 fade_ms;",
        "audio_inport f32 mix;",
        "audio_inport f64 beat_time = 0;",
        "audio_inport f32 beat_per_frame = 0;",
        "audio_inport f64 bar_length = 4;",
        "value_inport bool transport_playing;",
        "audio_outport out;",
    ]
    position = -1
    for declaration in required_in_order:
        current = source.find(declaration)
        if current <= position:
            raise ValueError(f"missing or reordered Nitro port: {declaration}")
        position = current
    for invariant in (
        "const i32 MAX_FRAMES = 24 * EC.samplerate;",
        "pow(2.0, semitones / 12.0)",
        "fmax(-24, fmin(24, pitch))",
        "readPlayback",
        "markBar",
        "cos(effective_mix * PI * 0.5)",
    ):
        if invariant not in source:
            raise ValueError(f"Nitro source invariant missing: {invariant}")


def legacy_audio_bars_source(source: str) -> str:
    """Adapt the integer Bars source to the old decimal-only native panel."""
    replacements = (
        ("value_inport i32 bars = 1;", "audio_inport f32 bars;"),
        ("i32 selectedBars(i32 bars_value)", "i32 selectedBars(f32 bars_value)"),
        ("cast(bars_value, f32)", "bars_value"),
    )
    result = source
    for old, new in replacements:
        if result.count(old) != 1:
            raise ValueError(f"legacy Bars source transform lost invariant: {old!r}")
        result = result.replace(old, new)
    return result


def validate_built_document(
    payload: bytes,
    source: str,
    controls: dict[int, str],
    transport_id: int,
) -> LegacyDocument:
    """Reparse the output and enforce all structural postconditions."""
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    object_ids = [item["object_id"] for item in walk_objects(recovered.contents)]
    if object_ids != list(range(1, len(object_ids) + 1)):
        raise AssertionError("legacy object IDs must match depth-first stream order")

    all_text = json.dumps([recovered.metadata, recovered.contents], sort_keys=True)
    if TEMPLATE_UUID in all_text or TEMPLATE_NAME in all_text:
        raise AssertionError("template identity survived the rewrite")
    if all_text.count(DEVICE_UUID) != 3:
        raise AssertionError("Halftime UUID must occur in exactly three identity fields")
    if recovered.metadata["data"].get("device_name") != DEVICE_NAME:
        raise AssertionError("metadata device name does not match")
    if recovered.contents["data"].get("device_name(386)") != DEVICE_NAME:
        raise AssertionError("graph device name does not match")

    nitro = one_object(recovered.contents, NITRO_CLASS)
    if nitro["data"].get("code(6264)") != source:
        raise AssertionError("embedded Nitro source changed during serialization")
    connections = nitro["data"]["settings(6194)"]["data"]["inport_connections(614)"]
    if len(connections) != 8:
        raise AssertionError("Halftime must expose eight Nitro input connections")
    nitro_inputs = nitro["data"].get("nitro_inputs(15756)", [])
    nitro_outputs = nitro["data"].get("nitro_outputs(15757)", [])
    if len(nitro_inputs) != 9 or len(nitro_outputs) != 1:
        raise AssertionError("Halftime Nitro port metadata is incomplete")
    transports = objects_by_class(recovered.contents, TRANSPORT_CLASS)
    if len(transports) != 1 or transports[0]["object_id"] != transport_id:
        raise AssertionError("Halftime must contain exactly one host transport atom")
    transport_registrations = [
        item
        for item in recovered.contents["data"].get("child_components(173)", [])
        if item == {"object_ref": transport_id}
    ]
    if len(transport_registrations) != 1:
        raise AssertionError("host transport atom must be registered as a child component")
    if "output_connection_mask(11467)" in transports[0]["data"]:
        raise AssertionError("transport output mask must remain host-managed")

    observed_controls = {
        item["object_id"]: item["data"].get("name(374)")
        for item in objects_by_class(recovered.contents, DECIMAL_CLASS)
    }
    if observed_controls != controls:
        raise AssertionError("control IDs or names changed during serialization")

    specs_by_name = {spec.name: spec for spec in PARAMETERS}
    for item in objects_by_class(recovered.contents, DECIMAL_CLASS):
        name = item["data"].get("name(374)")
        spec = specs_by_name.get(name)
        if spec is None:
            raise AssertionError(f"unexpected Halftime control {name!r}")
        value_type = item["data"]["value_type(702)"]["data"]
        if value_type.get("value_origin(3014)") != spec.value_origin:
            raise AssertionError(f"{name} has the wrong knob-painting origin")
        if value_type.get("pixel_step_size(1988)") != spec.pixel_step_size:
            raise AssertionError(f"{name} must use automatic pointer sensitivity")
    return recovered


def build(template: bytes, source: str) -> tuple[bytes, dict[str, Any]]:
    """Build and validate Halftime from the exact reviewed template bytes."""
    if sha256(template) != TEMPLATE_SHA256:
        raise ValueError("the extracted template hash does not match the reviewed file")
    validate_source(source)

    parsed = parse_legacy_document(template)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    rewrite_metadata(document.metadata)
    controls, transport_id = rewrite_contents(document.contents, source)
    validate_object_references(document.contents)

    payload = serialize_legacy_document(document)
    recovered = validate_built_document(payload, source, controls, transport_id)
    second_payload = serialize_legacy_document(recovered)
    if second_payload != payload:
        raise AssertionError("parse/serialize/parse output is not deterministic")

    manifest = {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "device_type": "audio_to_audio",
        "category": "Audio FX",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
        "transport_object_id": transport_id,
        "controls": [
            {
                "name": spec.name,
                "minimum": spec.minimum,
                "maximum": spec.maximum,
                "default": spec.default,
                "step": spec.step,
                "value_origin": spec.value_origin,
                "pixel_step_size": spec.pixel_step_size,
                "label": spec.label,
            }
            for spec in PARAMETERS
        ],
        "maximum_buffer_seconds_per_bank": 24,
    }
    return payload, manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the Halftime Bitwig device.")
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path.home() / "Downloads" / ARCHIVE_NAME,
        help="path to the reviewed Caviio package",
    )
    parser.add_argument(
        "--panel-template",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "local" / "templates" / "caviio-glue-comp.bwdevice",
        help="hash-pinned current-document shell used by the custom GUI",
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="build the historical native Bitwig panel instead of the custom GUI",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "build" / "legacy",
        help="output directory of the historical donor route",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.legacy:
        from build_hybrid import build_candidate

        print(json.dumps(build_candidate(args.archive, args.panel_template, args.out), indent=2))
        return 0

    archive_data = args.archive.read_bytes()
    if sha256(archive_data) != ARCHIVE_SHA256:
        raise ValueError(
            f"archive hash mismatch for {args.archive}; refusing an unreviewed template"
        )
    with zipfile.ZipFile(args.archive) as package:
        template = package.read(TEMPLATE_MEMBER)

    source_path = Path(__file__).with_name("halftime.nitro")
    source = legacy_audio_bars_source(source_path.read_text(encoding="utf-8"))
    payload, manifest = build(template, source)

    args.out.mkdir(parents=True, exist_ok=True)
    output_path = args.out / f"{DEVICE_NAME}.bwdevice"
    output_path.write_bytes(payload)
    manifest.update(
        {
            "source": str(source_path),
            "source_variant": "legacy decimal Bars adapted to an audio input",
            "source_archive_sha256": ARCHIVE_SHA256,
            "output": str(output_path),
        }
    )
    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"built: {output_path}")
    print(f"uuid: {DEVICE_UUID}")
    print(f"bytes: {len(payload)}")
    print(f"sha256: {manifest['output_sha256']}")
    print("roundtrip: deterministic")
    print(f"manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    import runpy
    runpy.run_path(str(Path(__file__).with_name("build_hybrid.py")), run_name="__main__")
