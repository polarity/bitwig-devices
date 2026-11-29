"""Construct the minimal Normalizer legacy graph from source definitions.

This is an authoring intermediate for the 6.1 current-document projection. It
contains no extracted device document or preserved third-party panel branch.
"""
from __future__ import annotations

import uuid

from . import build as legacy


SOURCE_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, legacy.IDENTITY_SEED + "/source-graph"))
SOURCE_NAME = "Normalizer Source Graph"


def _object(ids, class_name, data):
    return {"class": class_name, "object_id": ids.take(), "data": data}


def _audio_proxy(ids, *, output=False):
    port = _object(ids, "float_core.audio_port(242)", {
        "name(498)": "", "description(4741)": "",
        "decorated_name(499)": " Audio in (PARENT)" if output else " Audio out (PARENT)",
        "is_inport(500)": output, "is_optional(1384)": False,
        "exclude_from_graph(7174)": False, "channel_count(372)": 3,
        "oversampling(13324)": 0,
    })
    return _object(ids, "float_core.proxy_out_port_component(50)" if output else
                   "float_core.proxy_in_port_component(154)", {
        "settings(6194)": legacy.component_settings(ids, x=0 if not output else 640, y=80),
        "port(301)": port,
    })


def _note_proxy(ids):
    port = _object(ids, "float_core.note_port(61)", {
        "name(498)": "", "description(4741)": "",
        "decorated_name(499)": " Note out", "is_inport(500)": False,
        "is_optional(1384)": False, "exclude_from_graph(7174)": False,
        "oversampling(13326)": 0,
    })
    return _object(ids, "float_core.proxy_in_port_component(154)", {
        "settings(6194)": legacy.component_settings(ids, x=0, y=0),
        "port(301)": port,
    })


def _parameter(ids, name, x):
    value_type = _object(ids, "float_core.decimal_value_type(123)", {
        "min(292)": 0.0, "max(293)": 1.0, "default_value(891)": 0.0,
        "domain(294)": 0, "engine_domain(295)": 0, "value_origin(3014)": 0,
        "pixel_step_size(1988)": -1.0, "unit(296)": 0,
        "decimal_digit_count(297)": 1, "edit_style(298)": 0,
        "parameter_smoothing(4433)": False,
        "allow_automation_curves(4434)": True,
    })
    return _object(ids, legacy.DECIMAL_CLASS, {
        "settings(6194)": legacy.component_settings(ids, x=x, y=160),
        "channel_count(607)": 0, "oversampling(608)": 0,
        "name(374)": name, "label(821)": "", "tooltip_text(823)": "",
        "preset_identifier(701)": name.upper(), "modulations_to_ignore(3826)": "",
        "value_type(702)": value_type, "value(712)": 0.0,
    })


def _panel(ids):
    grid = _object(ids, "float_core.grid_panel_item(1681)", {
        "layout_settings(6226)": None,
        "items(6221)": [], "border_style(6228)": 0,
        "title(6242)": "", "show_title(6243)": False,
        "title_color(6522)": 6, "brightness(6245)": 1,
    })
    return _object(ids, "float_core.panel(1680)", {
        "name(6211)": "Main", "root_item(6212)": grid,
        "width(6232)": 56, "height(6233)": 34, "expressions(6277)": [],
    })


def graph(gain_source: str, loudness_source: str, trigger_source: str):
    """Return a Normalizer graph built without a donor archive."""
    legacy.validate_source(gain_source, loudness_source, trigger_source)
    ids = legacy.ObjectIds(1)
    input_proxy = _audio_proxy(ids)
    parameters = [_parameter(ids, spec.name, 72 + i * 56)
                  for i, spec in enumerate(legacy.PARAMETERS)]
    primary = legacy.make_nitro(
        ids, source=gain_source,
        connections=[legacy.connection(ids, input_proxy, 0)] +
                    [legacy.connection(ids, parameter, 0) for parameter in parameters],
        inputs=legacy.GAIN_CLIPPER_INPUTS, outputs=legacy.GAIN_CLIPPER_OUTPUTS,
        x=392, y=80, persist_port_metadata=True,
    )
    output_proxy = _audio_proxy(ids, output=True)
    note_proxy = _note_proxy(ids)
    output_proxy["data"]["settings(6194)"]["data"]["inport_connections(614)"] = [
        legacy.connection(ids, {"object_ref": primary["object_id"]}, 0)]
    panel = _panel(ids)
    contents = _object(ids, "float_core.device_contents(151)", {
        "child_components(173)": [primary] +
            [{"object_ref": parameter["object_id"]} for parameter in parameters],
        "panels(6213)": [panel],
        "proxy_in_ports(177)": [{"object_ref": input_proxy["object_id"]}, note_proxy],
        "proxy_out_ports(178)": [output_proxy],
        "device_UUID(385)": SOURCE_UUID,
        "device_name(386)": SOURCE_NAME,
    })
    metadata = {"class": "meta", "object_id": 0, "data": {
        "device_uuid": SOURCE_UUID,
        "device_name": SOURCE_NAME,
    }}
    legacy.rewrite_metadata(metadata, source_uuid=SOURCE_UUID, source_name=SOURCE_NAME)
    legacy.rewrite_contents(contents, gain_source, loudness_source, trigger_source,
                            persist_port_metadata=True, source_uuid=SOURCE_UUID,
                            source_name=SOURCE_NAME, original_parameter_names=True)
    return legacy.LegacyDocument("", metadata, contents)
