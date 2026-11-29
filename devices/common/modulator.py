"""Original current-format modulator structural constructors.

Extracted unchanged from Gesture Loop so new modulators share the same shell.

Only structural class and field contracts are represented here. No factory
document, object payload, cipher key, or compiled host DSP is embedded.
"""

from __future__ import annotations

from typing import Any


def v(kind: str, data: Any = None) -> dict:
    return {"type": kind} if kind == "NullObject" else {"type": kind, "value": data}


def obj(class_id: int, name: str, fields: dict) -> dict:
    return {"class_id": class_id, "class_name": name, "fields": fields}


def settings(x: int = 0, y: int = 0, connections: list | None = None, *, polyphonic: bool = False) -> dict:
    return obj(236, "component_settings", {
        "desktop_settings#612": v("Object", obj(17, "desktop_settings", {
            "x#17": v("Int16", x), "y#18": v("Byte", y),
            "color#19": v("Color", [0.5, 0.5, 0.5, 1.0]),
        })),
        "inport_connections#614": v("ObjectList", connections or []),
        "is_polyphonic#615": v("Bool", polyphonic),
    })


def connection(source: dict, pending: list, outport: int = 0) -> dict:
    reference = v("ObjectRef", 0)
    pending.append((reference, source))
    return {"Object": obj(105, "inport_connection", {
        "source_component#248": reference,
        "outport_index#249": v("Byte", outport),
        "unconnected_value#6443": v("Double", 0.0),
    })}


def layout(x: int, y: int, width: int, height: int) -> dict:
    return obj(1694, "grid_panel_item_layout_settings", {
        "width#6217": v("Byte", width), "height#6218": v("Byte", height),
        "x#6215": v("Byte", x), "y#6216": v("Byte", y),
    })


def panel_item(class_id: int, name: str, model: dict | None, pending: list,
               extras: dict | None = None) -> dict:
    fields = {
        "layout_settings#6226": v("Object", layout(0, 0, 4, 4)),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", ""), "help_id#10543": v("String", ""),
        "help_location#10546": v("Byte", 0),
    }
    if model is not None:
        reference = v("ObjectRef", 0)
        pending.append((reference, model))
        fields["data_model#6220"] = reference
    fields.update(extras or {})
    return obj(class_id, name, fields)


def port(class_id: int) -> dict:
    fields = {
        "name#498": v("String", ""), "description#4741": v("String", ""),
        "decorated_name#499": v("String", ""), "is_inport#500": v("Bool", True),
        "is_optional#1384": v("Bool", False),
        "exclude_from_graph#7174": v("Bool", False),
    }
    if class_id == 242:
        fields["channel_count#372"] = v("Byte", 2)
        fields["oversampling#13324"] = v("Byte", 0)
    else:
        fields["oversampling#13326"] = v("Byte", 0)
    return obj(class_id, {242: "audio_port", 61: "note_port", 219: ""}[class_id], fields)


def walk(root: dict):
    yield root
    for field in root.get("fields", {}).values():
        if field["type"] == "Object":
            yield from walk(field["value"])
        elif field["type"] == "ObjectList":
            for entry in field["value"]:
                if "Object" in entry:
                    yield from walk(entry["Object"])


def resolve(body: dict, pending: list) -> None:
    ids = {id(item): index for index, item in enumerate(walk(body), 1)}
    for field, target in pending:
        field["value"] = ids[id(target)]


def modulator_shell() -> dict:
    pending: list[tuple[dict, dict]] = []
    bipolar = obj(1751, "boolean_panel_value", {
        "settings#6194": v("Object", settings()),
        "preset_identifier#6387": v("String", "GESTURE_LOOP_BIPOLAR"),
        "value#6386": v("Bool", False),
    })
    name_value = obj(1754, "string_panel_value", {
        "settings#6194": v("Object", settings()),
        "preset_identifier#6387": v("String", "GESTURE_LOOP_LABEL"),
        "value#6391": v("String", "Gesture Loop"),
    })
    source = obj(1929, "", {
        "settings#6194": v("Object", settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "port_color#10378": v("Int16", 6),
        "name#3639": v("String", "Gesture Loop"),
        "preset_identifier#3640": v("String", "GESTURE_LOOP_SOURCE"),
        "display_settings#5452": v("StringToObjectMap", []),
        "name_panel_value#6842": v("ObjectRef", 0),
    })
    knob = obj(1763, "bipolar_toggleable_decimal_value_atom", {
        "settings#6194": v("Object", settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "GESTURE_LOOP_MACRO"),
        "name#374": v("String", "Macro"), "short_name#821": v("String", "Macro"),
        "should_inherit_name#10561": v("Bool", False),
        "modulations_to_ignore#3826": v("String", ""),
        "value_type#702": v("Object", obj(123, "decimal_value_type", {
            "is_periodic#16666": v("Bool", False), "min#292": v("Double", 0.0),
            "max#293": v("Double", 1.0), "default_value#891": v("Double", 0.0),
            "domain#294": v("Byte", 0), "engine_domain#295": v("Byte", 0),
            "value_origin#3014": v("Byte", 0),
            "pixel_step_size#1988": v("Double", -1.0),
            "unit#296": v("Byte", 0),
            "parameter_smoothing#4433": v("Bool", False),
            "allow_automation_curves#4434": v("Bool", True),
        })),
        "allow_automation#7489": v("Bool", True),
        "allow_modulation#7490": v("Bool", True),
        "value#712": v("Double", 0.0),
        "bipolar_panel_value#6411": v("ObjectRef", 0),
        "name_panel_value#6841": v("ObjectRef", 0),
        "associated_modulation_source#6846": v("Object", source),
    })
    pending.extend(((knob["fields"]["bipolar_panel_value#6411"], bipolar),
                    (knob["fields"]["name_panel_value#6841"], name_value),
                    (source["fields"]["name_panel_value#6842"], name_value)))
    source["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"] = v(
        "ObjectList", [connection(knob, pending)])

    mapping = panel_item(1717, "mapping_source_panel_item", source, pending, {
        "attribute_id#11012": v("Byte", 255), "title#6241": v("String", ""),
        "filename#6258": v("String", ""),
    })
    label = panel_item(1762, "text_field_panel_item", name_value, pending, {
        "multiline#6402": v("Bool", False),
        "horizontal_alignment#6684": v("Byte", 0), "style#6685": v("Byte", 0),
    })
    toggle = panel_item(1702, "toggle_button_panel_item", bipolar, pending, {
        "attribute_id#11012": v("Byte", 255), "title#6241": v("String", "Bipolar"),
        "icon_name#6239": v("String", ""), "style#6240": v("Byte", 0),
        "label_style#6267": v("Byte", 0), "invert_value#6552": v("Bool", False),
        "is_selected#6719": v("Bool", False), "color#7527": v("Int16", 6),
        "font#7530": v("Byte", 0),
    })
    knob_item = panel_item(1687, "knob_panel_item", knob, pending, {
        "attribute_id#11012": v("Byte", 255), "title#6241": v("String", "Macro"),
        "knob_size#6223": v("Byte", 1), "knob_style#7055": v("Byte", 3),
        "label_color#7056": v("Int16", 6), "pie_color#7057": v("Int16", 6),
        "show_value_popup#10569": v("Bool", True),
        "show_value_popup_above#12359": v("Bool", False),
    })
    marker = panel_item(1683, "label_panel_item", None, pending, {
        "horizontal_alignment#6400": v("Byte", 1),
        "vertical_alignment#6401": v("Byte", 1),
        "text#6219": v("String", ""), "color#6520": v("Byte", 6),
        "font#7188": v("Byte", 0), "vertical#10780": v("Bool", False),
    })
    grid = obj(1681, "grid_panel_item", {
        "layout_settings#6226": v("NullObject"),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", ""), "help_id#10543": v("String", ""),
        "help_location#10546": v("Byte", 0),
        "items#6221": v("ObjectList", [{"Object": item} for item in
                                     (mapping, label, toggle, knob_item, marker)]),
        "help_group_id#10681": v("String", ""),
        "border_style#6228": v("Byte", 0), "corner_radius#10212": v("Byte", 0),
        "gradient_top#10213": v("Bool", False),
        "gradient_bottom#10214": v("Bool", False),
        "title#6242": v("String", ""), "show_title#6243": v("Bool", False),
        "title_color#6522": v("Byte", 6), "brightness#6245": v("Byte", 0),
    })
    panel = obj(1680, "panel", {
        "layout_settings#6226": v("NullObject"),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        "tooltip_text#6867": v("String", ""), "help_id#10543": v("String", ""),
        "help_location#10546": v("Byte", 0),
        "name#6211": v("String", "Main"), "root_item#6212": v("Object", grid),
        "width#6232": v("Byte", 24), "height#6233": v("Byte", 16),
        "width_is_resizeable#10404": v("Bool", False),
        "height_is_resizeable#10405": v("Bool", False),
        "expressions#6277": v("ObjectList", []),
    })
    proxies = [obj(154, "proxy_in_port_component", {
        "settings#6194": v("Object", settings()),
        "port#301": v("Object", port(class_id)),
    }) for class_id in (242, 61, 61, 219, 219, 219)]
    body = obj(1735, "modulator_contents", {
        "settings#6194": v("NullObject"),
        "child_components#173": v("ObjectList", [{"Object": item} for item in
                                                 (bipolar, name_value, knob)]),
        "panels#6213": v("ObjectList", [{"Object": panel}]),
        "proxy_in_ports#177": v("ObjectList", [{"Object": item} for item in proxies]),
        "proxy_out_ports#178": v("ObjectList", []),
        "fft_order#6566": v("Byte", 0),
        "analysis_fft_order#11047": v("Byte", 11),
        "analysis_fft_fall_speed#11110": v("Byte", 1),
        "context_menu_panel#6834": v("NullObject"),
        "inspector_panel#9820": v("NullObject"),
        "device_revision#13647": v("Byte", 1),
        "device_UUID#6369": v("Uuid", "00000000-0000-0000-0000-000000000000"),
        "device_name#6370": v("String", "Gesture Loop Shell"),
        "description#6371": v("String", "Original modulator authoring shell"),
        "creator#6372": v("String", "Polarity"),
        "comment#6373": v("String", ""), "keywords#6374": v("String", ""),
        "category#6375": v("String", "Interface"),
        "has_been_modified#6376": v("Bool", True),
        "detail_panel#6695": v("NullObject"),
        "accent_color#9796": v("Byte", 6),
        "can_be_polyphonic#6707": v("Bool", False),
        "should_be_polyphonic_by_default#6724": v("Bool", False),
        "should_enable_perform_mode_by_default#6725": v("Bool", False),
    })
    resolve(body, pending)
    metadata = {
        "application_version_name": v("String", "6.1.3"),
        "branch": v("String", ""), "comment": v("String", ""),
        "creator": v("String", "Polarity"),
        "device_category": v("String", "Interface"),
        # Host-written modulator metadata carries this key between category and
        # description; every host-accepted device in this repository sets it.
        "device_creator": v("String", "Polarity"),
        "device_description": v("String", "Original modulator authoring shell"),
        "device_id": v("String", "modulator:00000000-0000-0000-0000-000000000000"),
        "device_name": v("String", "Gesture Loop Shell"),
        "device_uuid": v("Uuid", "00000000-0000-0000-0000-000000000000"),
        "is_polyphonic": v("Bool", False),
        "revision_id": v("String", ""), "revision_no": v("Int32", 1),
        "tags": v("String", ""),
        "type": v("String", "application/bitwig-modulator"),
    }
    # Bitwig 6.1.3 versions each document type separately: factory devices
    # are at 209, factory modulators and Grid modules at 202. A modulator
    # header above 202 fails with InvalidDocumentVersionException on insert.
    # 200 is the version of the host-written modulator whose per-class field
    # shapes this shell was compared against.
    return {
        "header": {"format_version": 3, "serialization_format": 2,
                   "document_version": 200, "object_offset": 0,
                   "resources_offset": 0, "flags": 0},
        "metadata": {"class_id": 4, "class_name": "meta",
                     "wide_names": [False] * len(metadata), "fields": metadata},
        "body": body, "meta_nonce": "0" * 32, "body_nonce": "0" * 32,
    }


def component_templates() -> dict:
    trigger = obj(239, "trigger_atom", {
        "settings#6194": v("Object", settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "TRIGGER_TEMPLATE"),
        "name#374": v("String", "Trigger"),
        "short_name#821": v("WideString", "Trigger"),
        "should_inherit_name#10561": v("Bool", False),
    })
    port_info = obj(2428, "nitro_port_info", {
        "name#8557": v("String", ""), "desc#8558": v("String", ""),
        "channel_count#8559": v("Byte", 1), "index#8560": v("Byte", 0),
        "kind#8561": v("Byte", 1), "is_input#8562": v("Bool", True),
        "is_double_precision#10071": v("Bool", False),
        "is_compressed_mask#8563": v("Int32", 0xFFFFFF),
        "is_compressable#8564": v("Bool", False),
        "event_size#8565": v("Byte", 0), "event_type#8566": v("String", ""),
    })
    nitro = obj(1721, "nitro_atom", {
        "settings#6194": v("Object", settings()),
        "channel_count#607": v("Byte", 0), "oversampling#608": v("Byte", 0),
        "code_path#11357": v("String", ""),
        "code_storage#10421": v("ByteArray", []),
        "is_code_storage_binary_ast#14616": v("Bool", True),
        "use_code_path#11360": v("Bool", False),
        "fft_order#6567": v("Byte", 0),
        "nitro_properties#9972": v("ObjectList", []),
        "nitro_inputs#15756": v("ObjectList", [{"Object": port_info}]),
        "nitro_outputs#15757": v("ObjectList", []),
    })
    return {"body": obj(1735, "modulator_contents", {
                "child_components#173": v("ObjectList", [{"Object": trigger}, {"Object": nitro}]),
            })}
