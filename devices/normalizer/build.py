#!/usr/bin/env python3
"""Build the Bitwig 6.1 Normalizer from the reviewed DISPERSER document."""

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
    validate_no_forward_object_references,
)
from common.legacy_document import (  # noqa: E402
    LegacyDocument,
    maximum_object_id,
    objects_by_class,
    parse_legacy_document,
    serialize_legacy_document,
    validate_object_references,
    walk_objects,
)


ARCHIVE_NAME = "Caviio-20260830T211236Z-1-001.zip"
ARCHIVE_SHA256 = "0b0a6e26d8fedfbb49371fc5a2e712157da36e9ae5c7d6dae02f62e2af1cd036"
TEMPLATE_MEMBER = "Caviio/devices/My Devices/DISPERSER.bwdevice"
TEMPLATE_SHA256 = "b58833df75f3235c337fa37bea5533694f11b1e7087af7545a5488b592446fb5"
TEMPLATE_UUID = "80c0dc4c-d142-53a7-85ee-b91427819b66"
TEMPLATE_NAME = "DISPERSER"

IDENTITY_SEED = "https://github.com/polarity/bitwig.devices/devices/normalizer/v1"
DEVICE_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, IDENTITY_SEED))
DEVICE_NAME = "Normalizer"
DEVICE_REVISION = hashlib.sha1(IDENTITY_SEED.encode("utf-8")).hexdigest()
DEVICE_DESCRIPTION = "One-shot LUFS Short-Term normalization with PCM hard clipping"

NITRO_CLASS = "float_common_atoms.nitro_atom(1721)"
DECIMAL_CLASS = "float_core.decimal_value_atom(289)"
SETTABLE_DECIMAL_CLASS = "float_core.settable_decimal_value_atom(2037)"
BOOLEAN_CLASS = "float_core.boolean_value_atom(87)"
BOOLEAN_TYPE_CLASS = "float_core.boolean_value_type(198)"
TRIGGER_CLASS = "float_core.trigger_atom(239)"
VALUE_LED_CLASS = "float_core.value_led_atom(189)"
VU_METER_CLASS = "float_core.vu_meter_atom(40)"

NITRO_AUDIO_PORT_KIND = 1
NITRO_EVENT_PORT_KIND = 2
NITRO_VALUE_PORT_KIND = 3
VALUE_ORIGIN_MINIMUM = 0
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
    digits: int
    smoothing: bool
    settable: bool = False
    automatable: bool = True


PARAMETERS = (
    ParameterSpec(
        "Freq",
        "Gain",
        "dB",
        "Manual gain and additional drive into the PCM hard clipper",
        -36.0,
        36.0,
        0.0,
        1,
        False,
    ),
    ParameterSpec(
        "Amount",
        "Auto Gain",
        "dB",
        "Persistent one-shot correction written by Normalize",
        -36.0,
        36.0,
        0.0,
        1,
        False,
        True,
        False,
    ),
    ParameterSpec(
        "Pinch",
        "Ceiling",
        "dBFS",
        "Sample-peak ceiling of the non-oversampled PCM hard clipper",
        -24.0,
        0.0,
        -0.1,
        1,
        False,
    ),
    ParameterSpec(
        "Focus",
        "Target",
        "LUFS S",
        "Target for the next one-shot Normalize action",
        -36.0,
        0.0,
        -14.0,
        1,
        False,
    ),
)


@dataclass(frozen=True)
class PortSpec:
    name: str
    channels: int
    kind: int
    event_size: int = 0
    event_type: str = ""


GAIN_CLIPPER_INPUTS = (
    PortSpec("in", 2, NITRO_AUDIO_PORT_KIND),
    PortSpec("manual_gain_db", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("auto_gain_db", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("ceiling_dbfs", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("clip_enabled", 1, NITRO_VALUE_PORT_KIND),
)
GAIN_CLIPPER_OUTPUTS = (
    PortSpec("out", 2, NITRO_AUDIO_PORT_KIND),
    PortSpec("clip_activity", 1, NITRO_AUDIO_PORT_KIND),
)
LOUDNESS_INPUTS = (
    PortSpec("in", 2, NITRO_AUDIO_PORT_KIND),
    PortSpec("target_lufs", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("manual_gain_db", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("reset_count", 1, NITRO_VALUE_PORT_KIND),
    PortSpec("normalize_count", 1, NITRO_VALUE_PORT_KIND),
)
LOUDNESS_OUTPUTS = (
    PortSpec("out", 2, NITRO_AUDIO_PORT_KIND),
    PortSpec("current_lufs", 1, NITRO_VALUE_PORT_KIND),
    PortSpec("held_max_lufs", 1, NITRO_VALUE_PORT_KIND),
    PortSpec("auto_gain_request", 1, NITRO_EVENT_PORT_KIND, 4, "f32"),
    PortSpec("ready", 1, NITRO_AUDIO_PORT_KIND),
    PortSpec("limited", 1, NITRO_AUDIO_PORT_KIND),
)
TRIGGER_INPUTS = (PortSpec("in", 1, NITRO_EVENT_PORT_KIND, 0, "void"),)
TRIGGER_OUTPUTS = (PortSpec("out", 1, NITRO_VALUE_PORT_KIND),)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rewrite_metadata(
    metadata: dict[str, Any], *, source_uuid: str = TEMPLATE_UUID,
    source_name: str = TEMPLATE_NAME,
) -> None:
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


def configure_decimal_atom(atom: dict[str, Any], spec: ParameterSpec) -> None:
    data = atom["data"]
    data.update(
        {
            "channel_count(607)": 0,
            "oversampling(608)": 0,
            "name(374)": spec.name,
            "label(821)": spec.label,
            "tooltip_text(823)": spec.tooltip,
            "preset_identifier(701)": spec.name.upper().replace(" ", "_"),
            "modulations_to_ignore(3826)": "",
            "allow_automation(7489)": spec.automatable,
            "allow_modulation(7490)": False,
            "value(712)": spec.default,
        }
    )
    value_type = data["value_type(702)"]["data"]
    value_type.update(
        {
            "min(292)": spec.minimum,
            "max(293)": spec.maximum,
            "default_value(891)": spec.default,
            "domain(294)": 0,
            "engine_domain(295)": 0,
            "value_origin(3014)": VALUE_ORIGIN_MINIMUM,
            "pixel_step_size(1988)": AUTOMATIC_PIXEL_STEP,
            "unit(296)": 0,
            "decimal_digit_count(297)": spec.digits,
            "edit_style(298)": 0,
            "parameter_smoothing(4433)": spec.smoothing,
            "allow_automation_curves(4434)": spec.automatable,
        }
    )
    if spec.settable:
        atom["class"] = SETTABLE_DECIMAL_CLASS


def rewrite_parameters(
    contents: dict[str, Any], *, original_names: bool = False,
) -> dict[str, dict[str, Any]]:
    atoms = {
        atom["data"].get("name(374)"): atom
        for atom in objects_by_class(contents, DECIMAL_CLASS)
    }
    expected = {spec.name if original_names else spec.source_name for spec in PARAMETERS}
    if set(atoms) != expected:
        raise ValueError(f"template parameter set changed: {sorted(atoms)}")
    result: dict[str, dict[str, Any]] = {}
    for spec in PARAMETERS:
        atom = atoms[spec.name if original_names else spec.source_name]
        configure_decimal_atom(atom, spec)
        result[spec.name] = atom
    return result


def set_nitro_ports(
    ids: ObjectIds,
    atom: dict[str, Any],
    inputs: tuple[PortSpec, ...],
    outputs: tuple[PortSpec, ...],
) -> None:
    data = atom["data"]
    data["nitro_inputs(15756)"] = [
        nitro_port_info(
            ids,
            name=port.name,
            channel_count=port.channels,
            index=index,
            kind=port.kind,
            is_input=True,
            event_size=port.event_size,
            event_type=port.event_type,
        )
        for index, port in enumerate(inputs)
    ]
    data["nitro_outputs(15757)"] = [
        nitro_port_info(
            ids,
            name=port.name,
            channel_count=port.channels,
            index=index,
            kind=port.kind,
            is_input=False,
            event_size=port.event_size,
            event_type=port.event_type,
        )
        for index, port in enumerate(outputs)
    ]


def make_nitro(
    ids: ObjectIds,
    *,
    source: str,
    connections: list[dict[str, Any]],
    inputs: tuple[PortSpec, ...],
    outputs: tuple[PortSpec, ...],
    x: int,
    y: int,
    persist_port_metadata: bool = False,
) -> dict[str, Any]:
    atom_id = ids.take()
    atom = {
        "class": NITRO_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(
                ids, x=x, y=y, connections=connections, is_polyphonic=False
            ),
            "channel_count(607)": 0,
            "oversampling(608)": 0,
            "code(6264)": source,
            "fft_order(6567)": 0,
            "nitro_properties(9972)": [],
        },
    }
    if persist_port_metadata:
        set_nitro_ports(ids, atom, inputs, outputs)
    return atom


def make_boolean(ids: ObjectIds, *, name: str, default: bool, x: int, y: int) -> dict[str, Any]:
    atom_id = ids.take()
    return {
        "class": BOOLEAN_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(ids, x=x, y=y),
            "channel_count(607)": 0,
            "oversampling(608)": 0,
            "preset_identifier(701)": name.upper().replace(" ", "_"),
            "name(374)": name,
            "label(821)": "",
            "tooltip_text(823)": "Enable the non-oversampled PCM hard clipper",
            "modulations_to_ignore(3826)": "",
            "value_type(702)": {
                "class": BOOLEAN_TYPE_CLASS,
                "object_id": ids.take(),
                "data": {"icon_name(4755)": "", "default_value(6957)": default},
            },
            "allow_automation(7489)": True,
            "allow_modulation(7490)": False,
            "value(210)": default,
        },
    }


def make_trigger(ids: ObjectIds, *, name: str, x: int, y: int) -> dict[str, Any]:
    atom_id = ids.take()
    return {
        "class": TRIGGER_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(ids, x=x, y=y),
            "channel_count(607)": 0,
            "oversampling(608)": 0,
            "preset_identifier(701)": f"{name.upper()}_TRIGGER",
            "name(374)": name,
            "label(821)": name,
        },
    }


def make_display_value(
    ids: ObjectIds,
    *,
    name: str,
    label: str,
    source_id: int,
    source_outport: int,
    minimum: float,
    maximum: float,
    default: float,
    x: int,
    y: int,
) -> dict[str, Any]:
    atom_id = ids.take()
    spec = ParameterSpec(
        "",
        name,
        label,
        f"Read-only {name} display",
        minimum,
        maximum,
        default,
        1,
        False,
        True,
        False,
    )
    atom = {
        "class": SETTABLE_DECIMAL_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(
                ids,
                x=x,
                y=y,
                connections=[
                    connection(ids, {"object_ref": source_id}, source_outport)
                ],
            ),
            "channel_count(607)": 0,
            "oversampling(608)": 0,
            "name(374)": name,
            "label(821)": label,
            "tooltip_text(823)": spec.tooltip,
            "modulations_to_ignore(3826)": "",
            "value_type(702)": {
                "class": "float_core.decimal_value_type(123)",
                "object_id": ids.take(),
                "data": {
                    "min(292)": minimum,
                    "max(293)": maximum,
                    "default_value(891)": default,
                    "domain(294)": 0,
                    "engine_domain(295)": 0,
                    "value_origin(3014)": VALUE_ORIGIN_MINIMUM,
                    "pixel_step_size(1988)": AUTOMATIC_PIXEL_STEP,
                    "unit(296)": 0,
                    "decimal_digit_count(297)": 1,
                    "edit_style(298)": 0,
                    "parameter_smoothing(4433)": False,
                    "allow_automation_curves(4434)": False,
                },
            },
            "allow_automation(7489)": False,
            "allow_modulation(7490)": False,
            "value(712)": default,
        },
    }
    return atom


def make_value_led(
    ids: ObjectIds, *, source_id: int, source_outport: int, x: int, y: int
) -> dict[str, Any]:
    atom_id = ids.take()
    return {
        "class": VALUE_LED_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(
                ids,
                x=x,
                y=y,
                connections=[connection(ids, {"object_ref": source_id}, source_outport)],
            ),
            "channel_count(607)": 0,
        },
    }


def make_vu_meter(ids: ObjectIds, *, source_id: int, x: int, y: int) -> dict[str, Any]:
    atom_id = ids.take()
    return {
        "class": VU_METER_CLASS,
        "object_id": atom_id,
        "data": {
            "settings(6194)": component_settings(
                ids,
                x=x,
                y=y,
                connections=[connection(ids, {"object_ref": source_id}, 0)],
            ),
            "channel_count(607)": 0,
            "scale_style(2075)": 0,
        },
    }


def layout(ids: ObjectIds, *, x: int, y: int, width: int, height: int) -> dict[str, Any]:
    return {
        "class": "float_core.grid_panel_item_layout_settings(1694)",
        "object_id": ids.take(),
        "data": {
            "width(6217)": width,
            "height(6218)": height,
            "x(6215)": x,
            "y(6216)": y,
        },
    }


def knob_item(ids: ObjectIds, model_id: int, title: str, *, x: int, y: int) -> dict[str, Any]:
    return {
        "class": "float_core.knob_panel_item(1687)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=11, height=11),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "",
            "data_model(6220)": {"object_ref": model_id},
            "title(6241)": title,
            "style(6223)": 2,
        },
    }


def number_item(ids: ObjectIds, model_id: int, *, x: int, y: int, width: int = 12) -> dict[str, Any]:
    return {
        "class": "float_core.number_field_panel_item(1713)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=width, height=5),
            "is_visible(6309)": True,
            "is_enabled(6310)": False,
            "tooltip_text(6867)": "",
            "data_model(6220)": {"object_ref": model_id},
            "style(6540)": 2,
            "show_value_bar(6581)": False,
            "color(7526)": 999,
            "text_alignment(10029)": 1,
            "value_text(10034)": "",
        },
    }


def label_item(ids: ObjectIds, text: str, *, x: int, y: int, width: int) -> dict[str, Any]:
    return {
        "class": "float_core.label_panel_item(1683)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=width, height=3),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "",
            "text(6219)": text,
        },
    }


def toggle_item(ids: ObjectIds, model_id: int, title: str, *, x: int, y: int) -> dict[str, Any]:
    return {
        "class": "float_core.toggle_button_panel_item(1702)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=9, height=5),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "Enable the non-oversampled PCM hard clipper",
            "data_model(6220)": {"object_ref": model_id},
            "title(6241)": title,
            "icon_name(6239)": "",
            "style(6240)": 3,
            "label_style(6267)": 0,
            "invert_value(6552)": False,
            "is_selected(6719)": False,
            "color(7527)": 999,
            "font(7530)": 0,
        },
    }


def trigger_item(ids: ObjectIds, model_id: int, title: str, *, x: int, y: int, width: int) -> dict[str, Any]:
    return {
        "class": "float_core.trigger_panel_item(1880)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=width, height=5),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "",
            "data_model(6220)": {"object_ref": model_id},
            "title(6241)": title,
            "style(6694)": 0,
        },
    }


def led_item(ids: ObjectIds, model_id: int, *, x: int, y: int) -> dict[str, Any]:
    return {
        "class": "float_core.led_panel_item(1723)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=4, height=4),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "",
            "data_model(6220)": {"object_ref": model_id},
        },
    }


def meter_item(ids: ObjectIds, model_id: int, *, x: int, y: int) -> dict[str, Any]:
    return {
        "class": "float_core.meter_panel_item(1724)",
        "object_id": ids.take(),
        "data": {
            "layout_settings(6226)": layout(ids, x=x, y=y, width=7, height=24),
            "is_visible(6309)": True,
            "is_enabled(6310)": True,
            "tooltip_text(6867)": "Post-clip stereo sample-peak meter",
            "data_model(6742)": {"object_ref": model_id},
            "meter_style(6738)": 0,
            "meter_origin(6739)": 2,
        },
    }


def rebuild_panel(
    contents: dict[str, Any],
    ids: ObjectIds,
    models: dict[str, int],
) -> None:
    panel = one_object(contents, "float_core.panel(1680)")
    panel["data"].update(
        {
            "width(6232)": 56,
            "height(6233)": 34,
            "expressions(6277)": [],
        }
    )
    grid = panel["data"]["root_item(6212)"]
    grid["data"]["items(6221)"] = [
        knob_item(ids, models["Gain"], "Gain", x=1, y=1),
        knob_item(ids, models["Target"], "Target", x=12, y=1),
        knob_item(ids, models["Ceiling"], "Ceiling", x=23, y=1),
        toggle_item(ids, models["Clip"], "Clip", x=34, y=4),
        label_item(ids, "Current S", x=1, y=14, width=12),
        label_item(ids, "Held Max S", x=14, y=14, width=12),
        label_item(ids, "Auto Gain", x=27, y=14, width=12),
        number_item(ids, models["Current S"], x=1, y=17),
        number_item(ids, models["Held Max S"], x=14, y=17),
        number_item(ids, models["Auto Gain"], x=27, y=17),
        trigger_item(ids, models["Normalize"], "Normalize", x=1, y=23, width=12),
        trigger_item(ids, models["Reset"], "Reset", x=14, y=23, width=9),
        led_item(ids, models["Ready LED"], x=25, y=23),
        label_item(ids, "Ready", x=29, y=23, width=7),
        led_item(ids, models["Limit LED"], x=36, y=23),
        label_item(ids, "Limit", x=40, y=23, width=7),
        led_item(ids, models["Clip LED"], x=36, y=28),
        label_item(ids, "Clip", x=40, y=28, width=7),
        meter_item(ids, models["Meter"], x=48, y=1),
    ]
    grid["data"].update(
        {
            "border_style(6228)": 0,
            "title(6242)": "",
            "show_title(6243)": False,
            "title_color(6522)": 6,
            "brightness(6245)": 1,
        }
    )


def rewrite_contents(
    contents: dict[str, Any],
    gain_source: str,
    loudness_source: str,
    trigger_source: str,
    *,
    persist_port_metadata: bool = False,
    rebuild_device_panel: bool = True,
    controller_output_stage: str = "full",
    source_uuid: str = TEMPLATE_UUID,
    source_name: str = TEMPLATE_NAME,
    original_parameter_names: bool = False,
) -> dict[str, int]:
    if controller_output_stage not in {"auto", "displays", "leds", "full"}:
        raise ValueError(f"unknown controller output stage: {controller_output_stage}")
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

    parameters = rewrite_parameters(contents, original_names=original_parameter_names)
    gain = parameters["Gain"]
    auto_gain = parameters["Auto Gain"]
    ceiling = parameters["Ceiling"]
    target = parameters["Target"]
    primary = one_object(contents, NITRO_CLASS)
    primary_connections = primary["data"]["settings(6194)"]["data"]["inport_connections(614)"]
    if len(primary_connections) != 5:
        raise ValueError("reviewed template Nitro input count changed")
    target_connection = primary_connections[4]
    if target_connection["data"]["source_component(248)"]["object_id"] != target["object_id"]:
        raise ValueError("reviewed Target donor connection changed")
    input_proxy = primary_connections[0]["data"]["source_component(248)"]

    ids = ObjectIds(maximum_object_id(contents) + 1)
    clip = make_boolean(ids, name="Clip", default=True, x=160, y=148)
    normalize = make_trigger(ids, name="Normalize", x=160, y=204)
    reset = make_trigger(ids, name="Reset", x=160, y=260)

    normalize_counter = make_nitro(
        ids,
        source=trigger_source,
        connections=[connection(ids, normalize, 0)],
        inputs=TRIGGER_INPUTS,
        outputs=TRIGGER_OUTPUTS,
        x=268,
        y=204,
        persist_port_metadata=persist_port_metadata,
    )
    reset_counter = make_nitro(
        ids,
        source=trigger_source,
        connections=[connection(ids, reset, 0)],
        inputs=TRIGGER_INPUTS,
        outputs=TRIGGER_OUTPUTS,
        x=268,
        y=260,
        persist_port_metadata=persist_port_metadata,
    )
    loudness = make_nitro(
        ids,
        source=loudness_source,
        connections=[
            connection(ids, input_proxy, 0),
            connection(ids, target, 0),
            connection(ids, gain, 0),
            connection(ids, {"object_ref": reset_counter["object_id"]}, 0),
            connection(ids, {"object_ref": normalize_counter["object_id"]}, 0),
        ],
        inputs=LOUDNESS_INPUTS,
        outputs=LOUDNESS_OUTPUTS,
        x=392,
        y=232,
        persist_port_metadata=persist_port_metadata,
    )

    auto_settings = auto_gain["data"]["settings(6194)"]["data"]
    auto_settings["is_polyphonic(615)"] = False
    auto_settings["inport_connections(614)"] = [
        connection(ids, {"object_ref": loudness["object_id"]}, 3)
    ]

    current = held = ready_led = limit_led = None
    if controller_output_stage in {"displays", "leds", "full"}:
        current = make_display_value(
            ids,
            name="Current S",
            label="LUFS S",
            source_id=loudness["object_id"],
            source_outport=1,
            minimum=-100.0,
            maximum=0.0,
            default=-100.0,
            x=548,
            y=204,
        )
        held = make_display_value(
            ids,
            name="Held Max S",
            label="LUFS S",
            source_id=loudness["object_id"],
            source_outport=2,
            minimum=-100.0,
            maximum=0.0,
            default=-100.0,
            x=548,
            y=260,
        )
    if controller_output_stage in {"leds", "full"}:
        ready_led = make_value_led(
            ids, source_id=loudness["object_id"], source_outport=4, x=548, y=316
        )
        limit_led = make_value_led(
            ids, source_id=loudness["object_id"], source_outport=5, x=548, y=372
        )
    clip_led = make_value_led(ids, source_id=primary["object_id"], source_outport=1, x=548, y=428)
    vu_meter = make_vu_meter(ids, source_id=primary["object_id"], x=548, y=484)

    primary["data"]["code(6264)"] = gain_source
    primary["data"]["settings(6194)"]["data"]["is_polyphonic(615)"] = False
    primary["data"]["settings(6194)"]["data"]["inport_connections(614)"] = [
        connection(ids, {"object_ref": loudness["object_id"]}, 0),
        connection(ids, {"object_ref": gain["object_id"]}, 0),
        primary_connections[2],
        primary_connections[3],
        connection(ids, clip, 0),
    ]
    if persist_port_metadata:
        set_nitro_ports(ids, primary, GAIN_CLIPPER_INPUTS, GAIN_CLIPPER_OUTPUTS)
    else:
        primary["data"].pop("nitro_inputs(15756)", None)
        primary["data"].pop("nitro_outputs(15757)", None)

    child_components = data["child_components(173)"]
    child_components[:] = [
        normalize_counter,
        {"object_ref": normalize["object_id"]},
        reset_counter,
        {"object_ref": reset["object_id"]},
        loudness,
        {"object_ref": target["object_id"]},
        {"object_ref": gain["object_id"]},
        primary,
        {"object_ref": auto_gain["object_id"]},
        {"object_ref": ceiling["object_id"]},
        {"object_ref": clip["object_id"]},
        vu_meter,
        clip_led,
    ]
    child_components.extend(
        item for item in (current, held, ready_led, limit_led) if item is not None
    )

    model_ids = {
        "Gain": gain["object_id"],
        "Target": target["object_id"],
        "Ceiling": ceiling["object_id"],
        "Auto Gain": auto_gain["object_id"],
        "Clip": clip["object_id"],
        "Normalize": normalize["object_id"],
        "Reset": reset["object_id"],
        "Clip LED": clip_led["object_id"],
        "Meter": vu_meter["object_id"],
    }
    if current is not None and held is not None:
        model_ids.update(
            {"Current S": current["object_id"], "Held Max S": held["object_id"]}
        )
    if ready_led is not None and limit_led is not None:
        model_ids.update(
            {"Ready LED": ready_led["object_id"], "Limit LED": limit_led["object_id"]}
        )
    if rebuild_device_panel:
        if controller_output_stage != "full":
            raise ValueError("the Normalizer panel requires the full controller output stage")
        rebuild_panel(contents, ids, model_ids)
    mapping = renumber_objects_in_stream_order(contents)
    validate_no_forward_object_references(contents)
    return {name: mapping[object_id] for name, object_id in model_ids.items()}


def validate_source(gain_source: str, loudness_source: str, trigger_source: str) -> None:
    for invariant in (
        "value_inport bool clip_enabled = true;",
        "0.010 * EC.samplerate.f32",
        "fmax(-ceiling, fmin(ceiling, driven))",
        "0.500 * EC.samplerate.f32",
    ):
        if invariant not in gain_source:
            raise ValueError(f"gain/clipper Nitro invariant missing: {invariant}")
    for invariant in (
        "const i32 WINDOW_BLOCKS = 30;",
        "EC.samplerate / 10",
        "1681.974450955533",
        "38.13547087602444",
        "-0.691 + 10.0 * log10(window_energy)",
        "target_lufs.f64 - held_value - manual_gain_db.f64",
        "event_outport f32 auto_gain_request;",
    ):
        if invariant not in loudness_source:
            raise ValueError(f"loudness Nitro invariant missing: {invariant}")
    for invariant in ("event_inport void in", "count++;", "send out count;"):
        if invariant not in trigger_source:
            raise ValueError(f"trigger Nitro invariant missing: {invariant}")


def registered_child_ids(contents: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for child in contents["data"].get("child_components(173)", []):
        if "object_ref" in child:
            ids.add(child["object_ref"])
        elif isinstance(child.get("object_id"), int):
            ids.add(child["object_id"])
    return ids


def validate_built_document(
    payload: bytes,
    sources: tuple[str, str, str],
    models: dict[str, int],
    *,
    persist_port_metadata: bool = False,
    expect_normalizer_panel: bool = True,
    controller_output_stage: str = "full",
) -> LegacyDocument:
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    validate_no_forward_object_references(recovered.contents)
    object_ids = [item["object_id"] for item in walk_objects(recovered.contents)]
    if object_ids != list(range(1, len(object_ids) + 1)):
        raise AssertionError("legacy object IDs must match depth-first stream order")

    all_text = json.dumps([recovered.metadata, recovered.contents], sort_keys=True)
    if TEMPLATE_UUID in all_text or TEMPLATE_NAME in all_text:
        raise AssertionError("template identity survived the rewrite")
    if all_text.count(DEVICE_UUID) != 3:
        raise AssertionError("Normalizer UUID must occur in exactly three identity fields")
    if recovered.metadata["data"].get("device_name") != DEVICE_NAME:
        raise AssertionError("metadata device name does not match")

    nitros = objects_by_class(recovered.contents, NITRO_CLASS)
    if len(nitros) != 4:
        raise AssertionError("Normalizer must contain gain, loudness, and two trigger Nitro atoms")
    source_counts = {source: 0 for source in sources}
    for atom in nitros:
        source = atom["data"].get("code(6264)")
        if source in source_counts:
            source_counts[source] += 1
        inputs = atom["data"].get("nitro_inputs(15756)", [])
        outputs = atom["data"].get("nitro_outputs(15757)", [])
        connections = atom["data"]["settings(6194)"]["data"]["inport_connections(614)"]
        if persist_port_metadata:
            if len(inputs) != len(connections):
                raise AssertionError("Nitro input metadata and graph connections differ")
            if [item["data"]["index(8560)"] for item in inputs] != list(range(len(inputs))):
                raise AssertionError("Nitro input metadata indices are not sequential")
            if [item["data"]["index(8560)"] for item in outputs] != list(range(len(outputs))):
                raise AssertionError("Nitro output metadata indices are not sequential")
        elif inputs or outputs:
            raise AssertionError("compiler-derived Nitro ports must not persist stale metadata")
    if sorted(source_counts.values()) != [1, 1, 2]:
        raise AssertionError(f"embedded Nitro source counts changed: {source_counts}")

    children = registered_child_ids(recovered.contents)
    executable_classes = {
        NITRO_CLASS,
        DECIMAL_CLASS,
        SETTABLE_DECIMAL_CLASS,
        BOOLEAN_CLASS,
        TRIGGER_CLASS,
        VALUE_LED_CLASS,
        VU_METER_CLASS,
    }
    executable_ids = {
        item["object_id"]
        for item in walk_objects(recovered.contents)
        if item["class"] in executable_classes
    }
    if not executable_ids.issubset(children):
        raise AssertionError(f"unregistered executable children: {sorted(executable_ids - children)}")

    settable = objects_by_class(recovered.contents, SETTABLE_DECIMAL_CLASS)
    names = {item["data"].get("name(374)") for item in settable}
    expected_settable = {"Auto Gain"}
    if controller_output_stage in {"displays", "leds", "full"}:
        expected_settable.update({"Current S", "Held Max S"})
    if names != expected_settable:
        raise AssertionError(f"settable value contract changed: {sorted(names)}")
    transient_displays = [
        item for item in settable if item["data"].get("name(374)") in {"Current S", "Held Max S"}
    ]
    if any("preset_identifier(701)" in item["data"] for item in transient_displays):
        raise AssertionError("live LUFS displays must not be saved as project parameters")
    auto = next(item for item in settable if item["data"].get("name(374)") == "Auto Gain")
    auto_connections = auto["data"]["settings(6194)"]["data"]["inport_connections(614)"]
    if len(auto_connections) != 1 or auto_connections[0]["data"]["outport_index(249)"] != 3:
        raise AssertionError("Auto Gain must be driven only by the Normalize event")
    if auto["data"].get("value(712)") != 0.0:
        raise AssertionError("Auto Gain default must be 0 dB")

    required_models = {
        "Gain",
        "Target",
        "Ceiling",
        "Auto Gain",
        "Clip",
        "Normalize",
        "Reset",
        "Clip LED",
        "Meter",
    }
    if controller_output_stage in {"displays", "leds", "full"}:
        required_models.update({"Current S", "Held Max S"})
    if controller_output_stage in {"leds", "full"}:
        required_models.update({"Ready LED", "Limit LED"})
    if set(models) != required_models:
        raise AssertionError("panel model map is incomplete")
    if expect_normalizer_panel:
        if len(objects_by_class(recovered.contents, "float_core.trigger_panel_item(1880)")) != 2:
            raise AssertionError("Normalize and Reset trigger panel items are required")
        if len(objects_by_class(recovered.contents, "float_core.meter_panel_item(1724)")) != 1:
            raise AssertionError("one post-clip meter panel item is required")
    return recovered


def build(
    template: bytes,
    gain_source: str,
    loudness_source: str,
    trigger_source: str,
    *,
    enforce_source_contract: bool = True,
    persist_port_metadata: bool = False,
    rebuild_device_panel: bool = True,
    controller_output_stage: str = "full",
) -> tuple[bytes, dict[str, Any]]:
    if sha256(template) != TEMPLATE_SHA256:
        raise ValueError("the extracted template hash does not match the reviewed file")
    if enforce_source_contract:
        validate_source(gain_source, loudness_source, trigger_source)
    parsed = parse_legacy_document(template)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    rewrite_metadata(document.metadata)
    models = rewrite_contents(
        document.contents,
        gain_source,
        loudness_source,
        trigger_source,
        persist_port_metadata=persist_port_metadata,
        rebuild_device_panel=rebuild_device_panel,
        controller_output_stage=controller_output_stage,
    )
    validate_object_references(document.contents)
    payload = serialize_legacy_document(document)
    recovered = validate_built_document(
        payload,
        (gain_source, loudness_source, trigger_source),
        models,
        persist_port_metadata=persist_port_metadata,
        expect_normalizer_panel=rebuild_device_panel,
        controller_output_stage=controller_output_stage,
    )
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("parse/serialize/parse output is not deterministic")

    manifest = {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "device_type": "audio_to_audio",
        "category": "Audio FX",
        "target_bitwig_version": "6.1.0",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": {
            "gain_clipper": sha256(gain_source.encode("utf-8")),
            "loudness_controller": sha256(loudness_source.encode("utf-8")),
            "trigger_counter": sha256(trigger_source.encode("utf-8")),
        },
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
        "models": models,
        "persisted_nitro_port_metadata": persist_port_metadata,
        "normalizer_panel": rebuild_device_panel,
        "controller_output_stage": controller_output_stage,
        "dsp": {
            "short_term_window_seconds": 3.0,
            "update_hz": 10,
            "k_weighting": "ITU-R BS.1770-5",
            "channel_weights": [1.0, 1.0],
            "gain_ramp_ms": 10,
            "clip_hold_ms": 500,
            "oversampling": False,
            "lookahead": False,
            "latency_samples": 0,
        },
    }
    return payload, manifest


def build_identity_probe(template: bytes) -> tuple[bytes, dict[str, Any]]:
    """Rename only the reviewed donor to prove the registered loader baseline."""
    if sha256(template) != TEMPLATE_SHA256:
        raise ValueError("the extracted template hash does not match the reviewed file")
    parsed = parse_legacy_document(template)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    rewrite_metadata(document.metadata)
    document.contents["data"].update(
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
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("identity probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "identity-only",
        "source_template_sha256": TEMPLATE_SHA256,
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_controls_probe(template: bytes) -> tuple[bytes, dict[str, Any]]:
    """Add only the Normalizer controls, including persistent Auto Gain."""
    payload, _ = build_identity_probe(template)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    rewrite_parameters(document.contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("controls probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "controls-only",
        "source_template_sha256": TEMPLATE_SHA256,
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_primary_probe(template: bytes, source: str) -> tuple[bytes, dict[str, Any]]:
    """Add the Clip value input to the otherwise stable controls probe."""
    payload, _ = build_controls_probe(template)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    primary = one_object(contents, NITRO_CLASS)
    connections = primary["data"]["settings(6194)"]["data"]["inport_connections(614)"]
    if len(connections) != 5:
        raise ValueError("reviewed primary input count changed")
    displaced_target = connections[4]["data"]["source_component(248)"]
    displaced_target_id = displaced_target["object_id"]
    children = contents["data"]["child_components(173)"]
    for index, child in enumerate(children):
        if child == {"object_ref": displaced_target_id}:
            children[index] = displaced_target
            break
    else:
        raise ValueError("reviewed Target child registration changed")
    ids = ObjectIds(maximum_object_id(contents) + 1)
    clip = make_boolean(ids, name="Clip", default=True, x=160, y=148)
    connections[4] = connection(ids, clip, 0)
    primary["data"]["code(6264)"] = source
    children.append({"object_ref": clip["object_id"]})
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("primary probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "primary-value-input",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_meter_probe(
    template: bytes, primary_source: str, meter_source: str
) -> tuple[bytes, dict[str, Any]]:
    """Add only the post-output VU atom to the stable primary probe."""
    payload, _ = build_primary_probe(template, primary_source)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    primary = one_object(contents, NITRO_CLASS)
    primary["data"]["code(6264)"] = meter_source
    ids = ObjectIds(maximum_object_id(contents) + 1)
    meter = make_vu_meter(ids, source_id=primary["object_id"], x=548, y=484)
    contents["data"]["child_components(173)"].append(meter)
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("meter probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "primary-plus-vu-meter",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(meter_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_meter_led_probe(
    template: bytes, primary_source: str, meter_source: str
) -> tuple[bytes, dict[str, Any]]:
    """Add the audio-rate clip LED to the stable meter probe."""
    payload, _ = build_meter_probe(template, primary_source, meter_source)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    primary = one_object(contents, NITRO_CLASS)
    ids = ObjectIds(maximum_object_id(contents) + 1)
    led = make_value_led(
        ids, source_id=primary["object_id"], source_outport=1, x=548, y=428
    )
    contents["data"]["child_components(173)"].append(led)
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("meter/LED probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "primary-plus-vu-meter-and-led",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(meter_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_trigger_probe(
    template: bytes,
    primary_source: str,
    meter_source: str,
    trigger_source: str,
) -> tuple[bytes, dict[str, Any]]:
    """Add one trigger and its event-to-value counter to the stable output probe."""
    payload, _ = build_meter_led_probe(template, primary_source, meter_source)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    ids = ObjectIds(maximum_object_id(contents) + 1)
    trigger = make_trigger(ids, name="Normalize", x=160, y=204)
    counter = make_nitro(
        ids,
        source=trigger_source,
        connections=[connection(ids, trigger, 0)],
        inputs=TRIGGER_INPUTS,
        outputs=TRIGGER_OUTPUTS,
        x=268,
        y=204,
        persist_port_metadata=False,
    )
    children = contents["data"]["child_components(173)"]
    children.extend([counter, {"object_ref": trigger["object_id"]}])
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("trigger probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "single-trigger-counter",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(trigger_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_controller_probe(
    template: bytes,
    primary_source: str,
    meter_source: str,
    trigger_source: str,
    controller_source: str,
) -> tuple[bytes, dict[str, Any]]:
    """Add both trigger counters and an otherwise unconsumed loudness controller."""
    payload, _ = build_meter_led_probe(template, primary_source, meter_source)
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    primary = one_object(contents, NITRO_CLASS)
    proxy_id = primary["data"]["settings(6194)"]["data"]["inport_connections(614)"][0][
        "data"
    ]["source_component(248)"]["object_id"]
    named_values = {
        item["data"].get("name(374)"): item
        for class_name in (DECIMAL_CLASS, SETTABLE_DECIMAL_CLASS)
        for item in objects_by_class(contents, class_name)
    }
    ids = ObjectIds(maximum_object_id(contents) + 1)
    normalize = make_trigger(ids, name="Normalize", x=160, y=204)
    reset = make_trigger(ids, name="Reset", x=160, y=260)
    normalize_counter = make_nitro(
        ids,
        source=trigger_source,
        connections=[connection(ids, normalize, 0)],
        inputs=TRIGGER_INPUTS,
        outputs=TRIGGER_OUTPUTS,
        x=268,
        y=204,
        persist_port_metadata=False,
    )
    reset_counter = make_nitro(
        ids,
        source=trigger_source,
        connections=[connection(ids, reset, 0)],
        inputs=TRIGGER_INPUTS,
        outputs=TRIGGER_OUTPUTS,
        x=268,
        y=260,
        persist_port_metadata=False,
    )
    loudness = make_nitro(
        ids,
        source=controller_source,
        connections=[
            connection(ids, {"object_ref": proxy_id}, 0),
            connection(ids, {"object_ref": named_values["Target"]["object_id"]}, 0),
            connection(ids, {"object_ref": named_values["Gain"]["object_id"]}, 0),
            connection(ids, {"object_ref": reset_counter["object_id"]}, 0),
            connection(ids, {"object_ref": normalize_counter["object_id"]}, 0),
        ],
        inputs=LOUDNESS_INPUTS,
        outputs=LOUDNESS_OUTPUTS,
        x=392,
        y=232,
        persist_port_metadata=False,
    )
    children = contents["data"]["child_components(173)"]
    children.extend(
        [
            normalize_counter,
            {"object_ref": normalize["object_id"]},
            reset_counter,
            {"object_ref": reset["object_id"]},
            loudness,
        ]
    )
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("controller probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "unconsumed-loudness-controller",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(controller_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_auto_gain_probe(
    template: bytes,
    primary_source: str,
    meter_source: str,
    trigger_source: str,
    controller_source: str,
) -> tuple[bytes, dict[str, Any]]:
    """Connect only the controller's Auto Gain request to persistent state."""
    payload, _ = build_controller_probe(
        template, primary_source, meter_source, trigger_source, controller_source
    )
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    loudness = next(
        atom
        for atom in objects_by_class(contents, NITRO_CLASS)
        if atom["data"].get("code(6264)") == controller_source
    )
    auto = next(
        atom
        for atom in objects_by_class(contents, SETTABLE_DECIMAL_CLASS)
        if atom["data"].get("name(374)") == "Auto Gain"
    )
    ids = ObjectIds(maximum_object_id(contents) + 1)
    auto["data"]["settings(6194)"]["data"]["inport_connections(614)"] = [
        connection(ids, loudness, 2)
    ]
    children = contents["data"]["child_components(173)"]
    for index, child in enumerate(children):
        if child.get("object_id") == loudness["object_id"]:
            children[index] = {"object_ref": loudness["object_id"]}
            break
    else:
        raise ValueError("controller child definition is missing")
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("Auto Gain probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "controller-to-persistent-auto-gain",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(controller_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_display_probe(
    template: bytes,
    primary_source: str,
    meter_source: str,
    trigger_source: str,
    controller_source: str,
) -> tuple[bytes, dict[str, Any]]:
    """Add the two read-only LUFS fields to the stable Auto Gain probe."""
    payload, _ = build_auto_gain_probe(
        template, primary_source, meter_source, trigger_source, controller_source
    )
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    loudness = next(
        atom
        for atom in objects_by_class(contents, NITRO_CLASS)
        if atom["data"].get("code(6264)") == controller_source
    )
    ids = ObjectIds(maximum_object_id(contents) + 1)
    current = make_display_value(
        ids,
        name="Current S",
        label="LUFS S",
        source_id=loudness["object_id"],
        source_outport=0,
        minimum=-100.0,
        maximum=0.0,
        default=-100.0,
        x=548,
        y=204,
    )
    held = make_display_value(
        ids,
        name="Held Max S",
        label="LUFS S",
        source_id=loudness["object_id"],
        source_outport=1,
        minimum=-100.0,
        maximum=0.0,
        default=-100.0,
        x=548,
        y=260,
    )
    contents["data"]["child_components(173)"].extend([current, held])
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("display probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "controller-plus-lufs-displays",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(controller_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def build_value_led_probe(
    template: bytes,
    primary_source: str,
    meter_source: str,
    trigger_source: str,
    controller_source: str,
) -> tuple[bytes, dict[str, Any]]:
    """Connect the controller's boolean value outputs to two LED atoms."""
    payload, _ = build_display_probe(
        template, primary_source, meter_source, trigger_source, controller_source
    )
    parsed = parse_legacy_document(payload)
    document = LegacyDocument(
        parsed.header,
        copy.deepcopy(parsed.metadata),
        copy.deepcopy(parsed.contents),
    )
    contents = document.contents
    loudness = next(
        atom
        for atom in objects_by_class(contents, NITRO_CLASS)
        if atom["data"].get("code(6264)") == controller_source
    )
    ids = ObjectIds(maximum_object_id(contents) + 1)
    ready = make_value_led(
        ids, source_id=loudness["object_id"], source_outport=3, x=548, y=316
    )
    limited = make_value_led(
        ids, source_id=loudness["object_id"], source_outport=4, x=548, y=372
    )
    contents["data"]["child_components(173)"].extend([ready, limited])
    renumber_objects_in_stream_order(contents)
    validate_object_references(contents)
    payload = serialize_legacy_document(document)
    recovered = parse_legacy_document(payload)
    validate_object_references(recovered.contents)
    if serialize_legacy_document(recovered) != payload:
        raise AssertionError("value LED probe roundtrip is not deterministic")
    return payload, {
        "schema": 1,
        "device_name": DEVICE_NAME,
        "device_uuid": DEVICE_UUID,
        "target_bitwig_version": "6.1.0",
        "probe": "controller-plus-value-leds",
        "source_template_sha256": TEMPLATE_SHA256,
        "source_sha256": sha256(controller_source.encode("utf-8")),
        "output_bytes": len(payload),
        "output_sha256": sha256(payload),
        "container": recovered.header[:12],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the Normalizer Bitwig device.")
    parser.add_argument('--legacy', action='store_true', help='build the historical native panel instead of the current GUI')
    parser.add_argument('--panel-template', type=Path,
                        default=Path(__file__).resolve().parents[2]/'local/templates/caviio-glue-comp.bwdevice',
                        help='hash-pinned current-container shell for the new GUI')
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path.home() / "Downloads" / ARCHIVE_NAME,
        help="path to the reviewed Caviio package",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "build" / "legacy",
        help="output directory of the historical donor route",
    )
    parser.add_argument(
        "--ui-state-probe",
        action="store_true",
        help="build the minimal Bitwig 6.1 UI/state ABI probe instead of production DSP",
    )
    parser.add_argument(
        "--persist-nitro-ports",
        action="store_true",
        help="persist experimental Nitro port descriptors instead of using compiler-derived ports",
    )
    parser.add_argument(
        "--keep-donor-panel",
        action="store_true",
        help="retain the donor panel while testing the complete Normalizer graph",
    )
    parser.add_argument(
        "--controller-output-stage",
        choices=("auto", "displays", "leds", "full"),
        default="full",
        help="limit controller consumers for isolated Bitwig 6.1 ABI probing",
    )
    parser.add_argument(
        "--identity-probe",
        action="store_true",
        help="build an identity-only copy of the reviewed donor as a loader baseline",
    )
    parser.add_argument(
        "--controls-probe",
        action="store_true",
        help="build the donor with only the Normalizer parameter/state contract",
    )
    parser.add_argument(
        "--primary-probe",
        action="store_true",
        help="build the stable controls probe plus the Clip value input",
    )
    parser.add_argument(
        "--meter-probe",
        action="store_true",
        help="build the stable primary probe plus the post-output VU atom",
    )
    parser.add_argument(
        "--meter-led-probe",
        action="store_true",
        help="build the stable meter probe plus the audio-rate clip LED",
    )
    parser.add_argument(
        "--trigger-probe",
        action="store_true",
        help="build the stable output probe plus one trigger/event counter",
    )
    parser.add_argument(
        "--controller-probe",
        action="store_true",
        help="build the stable output probe plus the unconsumed loudness controller",
    )
    parser.add_argument(
        "--auto-gain-probe",
        action="store_true",
        help="build the controller probe with only the persistent Auto Gain connection",
    )
    parser.add_argument(
        "--display-probe",
        action="store_true",
        help="build the Auto Gain probe plus both read-only LUFS value fields",
    )
    parser.add_argument(
        "--value-led-probe",
        action="store_true",
        help="build the display probe plus Ready and Limit value LEDs",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    # Preserve legacy experiment entry points, but make the new GUI the normal
    # build. build() remains the stable legacy API consumed by its transformer.
    legacy_mode = (args.legacy or any(value for key, value in vars(args).items() if key.endswith('_probe'))
                   or args.keep_donor_panel or args.persist_nitro_ports or args.controller_output_stage != 'full')
    if not legacy_mode:
        from build_hybrid import build_candidate
        print(json.dumps(build_candidate(args.archive, args.panel_template, args.out), indent=2))
        return 0
    archive_data = args.archive.read_bytes()
    if sha256(archive_data) != ARCHIVE_SHA256:
        raise ValueError(f"archive hash mismatch for {args.archive}")
    with zipfile.ZipFile(args.archive) as package:
        template = package.read(TEMPLATE_MEMBER)

    source_dir = Path(__file__).resolve().parent
    if sum(
        (
            args.identity_probe,
            args.controls_probe,
            args.primary_probe,
            args.meter_probe,
            args.meter_led_probe,
            args.trigger_probe,
            args.controller_probe,
            args.auto_gain_probe,
            args.display_probe,
            args.value_led_probe,
        )
    ) > 1:
        raise ValueError("choose only one structural probe")
    if args.value_led_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        trigger_path = source_dir / "probes" / "ui_trigger_counter.nitro"
        controller_path = source_dir / "probes" / "ui_loudness_controller.nitro"
        payload, manifest = build_value_led_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
            trigger_path.read_text(encoding="utf-8"),
            controller_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path, trigger_path, controller_path]
    elif args.display_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        trigger_path = source_dir / "probes" / "ui_trigger_counter.nitro"
        controller_path = source_dir / "probes" / "ui_loudness_controller.nitro"
        payload, manifest = build_display_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
            trigger_path.read_text(encoding="utf-8"),
            controller_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path, trigger_path, controller_path]
    elif args.auto_gain_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        trigger_path = source_dir / "probes" / "ui_trigger_counter.nitro"
        controller_path = source_dir / "probes" / "ui_loudness_controller.nitro"
        payload, manifest = build_auto_gain_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
            trigger_path.read_text(encoding="utf-8"),
            controller_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path, trigger_path, controller_path]
    elif args.controller_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        trigger_path = source_dir / "probes" / "ui_trigger_counter.nitro"
        controller_path = source_dir / "probes" / "ui_loudness_controller.nitro"
        payload, manifest = build_controller_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
            trigger_path.read_text(encoding="utf-8"),
            controller_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path, trigger_path, controller_path]
    elif args.trigger_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        trigger_path = source_dir / "probes" / "ui_trigger_counter.nitro"
        payload, manifest = build_trigger_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
            trigger_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path, trigger_path]
    elif args.meter_led_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        payload, manifest = build_meter_led_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path]
    elif args.meter_probe:
        primary_path = source_dir / "probes" / "primary_clip.nitro"
        meter_path = source_dir / "probes" / "ui_gain_clipper.nitro"
        payload, manifest = build_meter_probe(
            template,
            primary_path.read_text(encoding="utf-8"),
            meter_path.read_text(encoding="utf-8"),
        )
        source_paths = [meter_path]
    elif args.primary_probe:
        primary_source = (source_dir / "probes" / "primary_clip.nitro").read_text(
            encoding="utf-8"
        )
        payload, manifest = build_primary_probe(template, primary_source)
        source_paths = [source_dir / "probes" / "primary_clip.nitro"]
    elif args.controls_probe:
        payload, manifest = build_controls_probe(template)
        source_paths = []
    elif args.identity_probe:
        payload, manifest = build_identity_probe(template)
        source_paths: list[Path] = []
    elif args.ui_state_probe:
        source_paths = [
            source_dir / "probes" / "ui_gain_clipper.nitro",
            source_dir / "probes" / "ui_loudness_controller.nitro",
            source_dir / "probes" / "ui_trigger_counter.nitro",
        ]
    else:
        source_paths = [
            source_dir / "gain_clipper.nitro",
            source_dir / "loudness_controller.nitro",
            source_dir / "trigger_counter.nitro",
        ]
    if not any(
        (
            args.identity_probe,
            args.controls_probe,
            args.primary_probe,
            args.meter_probe,
            args.meter_led_probe,
            args.trigger_probe,
            args.controller_probe,
            args.auto_gain_probe,
            args.display_probe,
            args.value_led_probe,
        )
    ):
        gain_source, loudness_source, trigger_source = [
            path.read_text(encoding="utf-8") for path in source_paths
        ]
        payload, manifest = build(
            template,
            gain_source,
            loudness_source,
            trigger_source,
            enforce_source_contract=not args.ui_state_probe,
            persist_port_metadata=args.persist_nitro_ports,
            rebuild_device_panel=not args.keep_donor_panel,
            controller_output_stage=args.controller_output_stage,
        )
        manifest["probe"] = "ui-state" if args.ui_state_probe else None

    args.out.mkdir(parents=True, exist_ok=True)
    output_path = args.out / f"{DEVICE_NAME}.bwdevice"
    output_path.write_bytes(payload)
    manifest.update(
        {
            "sources": [str(path) for path in source_paths],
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
