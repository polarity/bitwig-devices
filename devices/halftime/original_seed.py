"""Construct the Halftime graph from original source, without a donor file."""
from __future__ import annotations

import uuid

from devices.normalizer import original_seed as common_seed
from devices.normalizer import build as common_legacy

from . import build as legacy


SOURCE_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, legacy.IDENTITY_SEED + "/source-graph"))
SOURCE_NAME = "Halftime Source Graph"


def graph(source: str):
    legacy.validate_source(source)
    ids = legacy.ObjectIds(1)
    input_proxy = common_seed._audio_proxy(ids)
    parameters = [common_seed._parameter(ids, spec.name, 72 + index * 56)
                  for index, spec in enumerate(legacy.PARAMETERS)]
    connections = [legacy.connection(ids, input_proxy, 0)] + [
        legacy.connection(ids, parameter, 0) for parameter in parameters]
    core = common_seed._object(ids, legacy.NITRO_CLASS, {
        "settings(6194)": legacy.component_settings(ids, x=392, y=80, connections=connections),
        "channel_count(607)": 0, "oversampling(608)": 0,
        "code(6264)": source, "fft_order(6567)": 0,
    })
    output_proxy = common_seed._audio_proxy(ids, output=True)
    output_proxy["data"]["settings(6194)"]["data"]["inport_connections(614)"] = [
        legacy.connection(ids, {"object_ref": core["object_id"]}, 0)]
    note_proxy = common_seed._note_proxy(ids)
    panel = common_seed._panel(ids)
    grid = panel["data"]["root_item(6212)"]
    grid["data"]["items(6221)"] = [
        common_legacy.knob_item(ids, parameter["object_id"], spec.name,
                                x=1 + index * 12, y=1)
        for index, (parameter, spec) in enumerate(zip(parameters, legacy.PARAMETERS))
    ]
    contents = common_seed._object(ids, "float_core.device_contents(151)", {
        "child_components(173)": [core] +
            [{"object_ref": parameter["object_id"]} for parameter in parameters],
        "panels(6213)": [panel],
        "proxy_in_ports(177)": [{"object_ref": input_proxy["object_id"]}, note_proxy],
        "proxy_out_ports(178)": [output_proxy],
        "device_UUID(385)": SOURCE_UUID,
        "device_name(386)": SOURCE_NAME,
    })
    metadata = {"class": "meta", "object_id": 0, "data": {
        "device_uuid": SOURCE_UUID, "device_name": SOURCE_NAME,
    }}
    legacy.rewrite_metadata(metadata, source_uuid=SOURCE_UUID, source_name=SOURCE_NAME)
    legacy.rewrite_contents(contents, source, source_uuid=SOURCE_UUID,
                            source_name=SOURCE_NAME, original_parameter_names=True)
    return legacy.LegacyDocument("", metadata, contents)
