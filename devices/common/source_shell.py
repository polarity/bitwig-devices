"""Construct a minimal current-format audio-effect authoring shell from sources.

The seed graph is locally authored. Device builders replace its parameters,
Nitro component, panel, identity, and compiled code before serialization.
"""
from __future__ import annotations

from pathlib import Path

from devices.common import document_graph as graph_helpers
from devices.halftime import build_hybrid as projection, current_format as audio_format
from devices.normalizer import current_format as document_format


ROOT = Path(__file__).resolve().parents[2]
v, obj = document_format.value, document_format.obj


def audio_effect() -> dict:
    """Return original structural templates, never a copied document payload."""
    source = (ROOT / "devices/halftime/halftime.nitro").read_text(encoding="utf-8")
    graph = projection.original_graph(source)
    document, _ = projection.project_graph(graph, document_format.shell(), b"")
    body = document["body"]
    objects = list(projection.h.iter_owned_objects(body))
    core = next(item for item in objects if item["class_id"] == 1721)
    for item in objects:
        if item["class_id"] == 289:
            item["fields"].update({
                "allow_automation#7489": v("Bool", True),
                "allow_modulation#7490": v("Bool", True),
            })
    panel = next(item for item in objects if item["class_id"] == 1680)
    grid = panel["fields"]["root_item#6212"]["value"]
    for entry in grid["fields"]["items#6221"]["value"]:
        item = entry["Object"]
        if item["class_id"] == 1687:
            item["fields"].update({
                "show_value_popup#10569": v("Bool", True),
                "attribute_id#11012": v("Int16", 255),
                "knob_style#7055": v("Byte", 3),
                "label_color#7056": v("Int16", 6),
                "pie_color#7057": v("Byte", 6),
            })
    input_atom = audio_format.audio_source()
    compensation = audio_format.delay_compensation()
    choice = document_format.theme_atom([
        {"id": index, "name": str(index)} for index in range(8)
    ])
    drawing = document_format.drawing_atom("")
    delay_template = obj(1438, "delay_placeholder_template", {
        "settings#6194": v("Object", document_format.component_settings()),
    })
    surface = document_format.surface_item(0, projection.lab.grid_layout(0, 0, 1, 1))
    popup = obj(1714, "popup_chooser_panel_item", {
        "layout_settings#6226": v("Object", projection.lab.grid_layout(0, 0, 1, 4)),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", ""),
        "data_model#6220": v("ObjectRef", 0),
        "attribute_id#11012": v("Int16", 457),
        "label_style#6262": v("Byte", 0), "style#6266": v("Byte", 7),
        "color#7528": v("Int16", 6),
    })
    label = obj(1683, "label_panel_item", {
        "layout_settings#6226": v("Object", projection.lab.grid_layout(0, 0, 1, 4)),
        "text#6219": v("String", ""), "color#6520": v("Int16", 6),
        "horizontal_alignment#6400": v("Byte", 1),
        "vertical_alignment#6401": v("Byte", 1),
    })
    old_children = body["fields"]["child_components#173"]["value"]
    body["fields"]["child_components#173"]["value"] = [
        {"Object": input_atom}, {"Object": compensation}, *old_children,
        {"Object": choice}, {"Object": drawing}, {"Object": delay_template},
    ]
    grid["fields"]["items#6221"]["value"].extend(
        ({"Object": popup}, {"Object": label}, {"Object": surface})
    )
    input_proxy = next(
        item for item in projection.h.iter_owned_objects(input_atom) if item["class_id"] == 154
    )
    all_objects = list(projection.h.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(all_objects, 1)}
    compensation_connection = compensation["fields"]["settings#6194"]["value"]["fields"][
        "inport_connections#614"
    ]["value"][0]["Object"]["fields"]["source_component#248"]
    compensation_connection.clear()
    compensation_connection.update(v("ObjectRef", ids[id(input_proxy)]))
    note_proxy = audio_format.proxy(note=True)
    body["fields"]["proxy_in_ports#177"] = v("ObjectList", [
        {"ObjectRef": ids[id(input_proxy)]}, {"Object": note_proxy},
    ])
    # The owned IDs changed when the note proxy was replaced. Recompute only
    # the new audio proxy reference, which precedes the replaced root branch.
    all_objects = list(projection.h.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(all_objects, 1)}
    body["fields"]["proxy_in_ports#177"]["value"][0]["ObjectRef"] = ids[id(input_proxy)]
    compensation_connection["value"] = ids[id(input_proxy)]
    assert core in all_objects
    return document


def note_effect() -> dict:
    """Provide local Note FX proxy and panel structures for note generators."""
    document = audio_effect()
    body = document["body"]
    audio_input = audio_format.proxy()
    note_input = audio_format.proxy(note=True)
    note_port = audio_format._port(note=True, output=True)
    note_port["fields"]["decorated_name#499"]["value"] = " Note in"
    note_port["fields"]["is_inport#500"]["value"] = True
    note_output = obj(50, "proxy_out_port_component", {
        "settings#6194": v("Object", document_format.component_settings(connections=[
            {"Object": obj(105, "inport_connection", {
                "source_component#248": v("NullObject"),
                "outport_index#249": v("Byte", 0),
                "unconnected_value#6443": v("Double", 0.0),
            })}
        ])),
        "port#301": v("Object", note_port),
    })
    body["fields"]["proxy_in_ports#177"] = v("ObjectList", [
        {"Object": audio_input}, {"Object": note_input},
    ])
    body["fields"]["proxy_out_ports#178"] = v("ObjectList", [
        {"Object": note_output},
    ])
    return document


def instrument() -> dict:
    """Provide an original event-input/stereo-output instrument shell."""
    document = audio_effect()
    body = document["body"]
    # Both input proxies must be owned by the generic module before any child
    # refers to them. The audio proxy initially belongs to the input source's
    # connection; leaving proxy_in_ports/0 as a forward ObjectRef makes the
    # host loader resolve it before that source has been deserialized.
    old = list(graph_helpers.iter_owned_objects(body))
    old_ids = {id(item): index for index, item in enumerate(old, 1)}
    input_source = body["fields"]["child_components#173"]["value"][0]["Object"]
    source_field = input_source["fields"]["settings#6194"]["value"]["fields"][
        "inport_connections#614"
    ]["value"][0]["Object"]["fields"]["source_component#248"]
    audio_proxy = source_field["value"]
    assert audio_proxy["class_id"] == 154
    source_field.clear()
    source_field.update(v("ObjectRef", 0))
    body["fields"]["proxy_in_ports#177"]["value"][0] = {"Object": audio_proxy}
    fields = body["fields"]
    body["fields"] = {"proxy_in_ports#177": fields["proxy_in_ports#177"],
                      **{key: value for key, value in fields.items() if key != "proxy_in_ports#177"}}
    current = list(graph_helpers.iter_owned_objects(body))
    ids = {id(item): index for index, item in enumerate(current, 1)}
    mapping = {old_ids[id(item)]: ids[id(item)] for item in current if id(item) in old_ids}
    for item in current:
        graph_helpers.update_direct_refs(item, lambda reference: mapping.get(reference, reference))
    source_field["value"] = ids[id(audio_proxy)]
    body["fields"]["device_type#391"] = v("Byte", 2)
    body["fields"]["suggest_for_note_input#4846"] = v("Bool", True)
    body["fields"]["suggest_for_audio_input#4847"] = v("Bool", False)
    metadata = document["metadata"]["fields"]
    metadata["device_type"] = v("String", "note_to_audio")
    metadata["has_audio_input"] = v("Bool", False)
    metadata["has_note_input"] = v("Bool", True)
    return document


def nitro_port(*, kind: int, channels: int, output: bool, name: str = "") -> dict:
    """Return a current-format Nitro port descriptor with explicit wire types."""
    return obj(2428, "nitro_port_info", {
        "name#8557": v("String", name), "desc#8558": v("String", ""),
        "channel_count#8559": v("Byte", channels), "index#8560": v("Byte", 0),
        "kind#8561": v("Byte", kind), "is_input#8562": v("Bool", not output),
        "is_double_precision#10071": v("Bool", False),
        "is_compressed_mask#8563": v("Int32", 16777215),
        "is_compressable#8564": v("Bool", False),
        "event_size#8565": v("Byte", 0), "event_type#8566": v("String", ""),
    })
