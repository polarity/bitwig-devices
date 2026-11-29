"""Original 6.1 document and panel constructors used by Normalizer."""
from __future__ import annotations

import json
from pathlib import Path

from . import build as legacy


ROOT = Path(__file__).resolve().parents[2]


def value(kind, data=None):
    return {"type": kind} if kind == "NullObject" else {"type": kind, "value": data}


def obj(cid, name, fields):
    return {"class_id": cid, "class_name": name, "fields": fields}


def field_types():
    raw = json.loads((ROOT / "schemas/bitwig-6.1-field-types.json").read_text(encoding="utf-8"))
    assert raw["schemaVersion"] == 1 and raw["formatVersion"] == 3
    return {int(fid): tuple(spec) for fid, spec in raw["fieldTypes"].items()}


def component_settings(*, x=0, y=0, connections=None):
    return obj(236, "component_settings", {
        "desktop_settings#612": value("Object", obj(17, "desktop_settings", {
            "x#17": value("Int16", x), "y#18": value("Int16", y),
            "color#19": value("Color", [0.5, 0.5, 0.5, 1.0]),
        })),
        "inport_connections#614": value("ObjectList", connections or []),
        "is_polyphonic#615": value("Bool", False),
    })


def theme_atom(themes):
    items = [{"Object": obj(258, "indexed_value_item", {
        "id#650": value("Byte", theme["id"]),
        "name#651": value("String", theme["name"]),
        "icon#9823": value("String", ""),
        "description#9824": value("String", ""),
        "deprecated#10795": value("Bool", False),
    })} for theme in themes]
    return obj(180, "indexed_value_atom", {
        "settings#6194": value("Object", component_settings()),
        "channel_count#607": value("Byte", 0),
        "oversampling#608": value("Byte", 0),
        "preset_identifier#701": value("String", "THEME"),
        "name#374": value("String", "Theme"),
        "short_name#821": value("String", "Theme"),
        "should_inherit_name#10561": value("Bool", False),
        "modulations_to_ignore#3826": value("String", ""),
        "value_type#702": value("Object", obj(155, "indexed_value_type", {
            "items#393": value("ObjectList", items),
            "default_value#6958": value("Byte", 0),
            "is_periodic#16667": value("Bool", False),
        })),
        "allow_automation#7489": value("Bool", False),
        "allow_modulation#7490": value("Bool", False),
        "value#457": value("Byte", 0),
    })


def drawing_atom(shader):
    return obj(5512, "", {
        "settings#6194": value("Object", component_settings()),
        "channel_count#607": value("Byte", 0),
        "name#374": value("String", ""),
        "prevent_parent_from_sleeping#11002": value("Bool", False),
        "preset_identifier#701": value("String", "PANEL_DRAWING"),
        "#16316": value("WideString", shader),
    })


def surface_item(model_id, layout):
    return obj(5517, "", {
        "layout_settings#6226": value("Object", layout),
        "is_visible#6309": value("Bool", True),
        "is_enabled#6310": value("Bool", True),
        "tooltip_text#6867": value("String", ""),
        "help_id#10543": value("String", ""),
        "help_location#10546": value("Byte", 0),
        "data_model#6220": value("ObjectRef", model_id),
    })


def number_item(model_id, layout):
    return obj(1713, "number_field_panel_item", {
        "layout_settings#6226": value("Object", layout),
        "is_visible#6309": value("Bool", True),
        "is_enabled#6310": value("Bool", False),
        "tooltip_text#6867": value("String", ""),
        "data_model#6220": value("ObjectRef", model_id),
        "style#6540": value("Byte", 1),
        "show_value_bar#6581": value("Bool", False),
        "color#7526": value("Int16", 6),
        "text_alignment#10029": value("Byte", 1),
        "value_text#10034": value("String", ""),
    })


def shell():
    """Create version-bound metadata and root defaults without a donor file."""
    metadata_fields = {
        "application_version_name": value("String", "6.1.3"),
        "branch": value("String", ""),
        "comment": value("String", ""),
        "creator": value("String", "Polarity"),
        "device_category": value("String", "Audio FX"),
        "device_creator": value("String", "Polarity"),
        "device_description": value("String", legacy.DEVICE_DESCRIPTION),
        "device_id": value("String", legacy.DEVICE_UUID),
        "device_name": value("String", legacy.DEVICE_NAME),
        "device_type": value("String", "audio_to_audio"),
        "device_uuid": value("Uuid", legacy.DEVICE_UUID),
        "has_audio_input": value("Bool", True),
        "has_audio_output": value("Bool", True),
        "has_note_input": value("Bool", False),
        "has_note_output": value("Bool", False),
        "preset_name": value("String", legacy.DEVICE_NAME),
        "revision_id": value("String", legacy.DEVICE_REVISION),
        "revision_no": value("Int32", 1),
        "suggest_for_audio_input": value("Bool", True),
        "suggest_for_note_input": value("Bool", False),
        "tags": value("String", "normalizer loudness gain clip hybrid"),
        "type": value("String", "application/bitwig-device"),
    }
    root = {
        "settings#6194": value("NullObject"),
        "fft_order#6566": value("Byte", 0),
        "analysis_fft_order#11047": value("Byte", 11),
        "analysis_fft_fall_speed#11110": value("Byte", 1),
        "context_menu_panel#6834": value("NullObject"),
        "inspector_panel#9820": value("NullObject"),
        "device_revision#13647": value("Byte", 1),
        "sleep_level_threshold#1977": value("Double", -96.0),
        "sleep_level_timeout#1978": value("Double", 0.05),
        "prevent_sleep#14608": value("Bool", False),
        "comment#388": value("String", ""),
        "keywords#389": value("String", "normalizer loudness gain clip hybrid"),
        "device_type#391": value("Byte", 0),
        "has_been_modified#392": value("Bool", True),
        "color_tint#13354": value("Color", [0.0, 0.0, 0.0, 0.0]),
        "header_area_panel#6417": value("NullObject"),
        "maximized_panel#7549": value("NullObject"),
        "synth_display_panel#10713": value("NullObject"),
        "synth_overview_panel#10727": value("NullObject"),
        "mixer_eq_panel#10992": value("NullObject"),
        "is_allowed_to_show_maximized_panel#10663": value("Bool", True),
    }
    return {
        "header": {"format_version": 3, "serialization_format": 2,
                   "document_version": 207, "object_offset": 0,
                   "resources_offset": 0, "flags": 0},
        "metadata": {"class_id": 4, "class_name": "meta",
                     "wide_names": [False] * len(metadata_fields), "fields": metadata_fields},
        "body": obj(151, "device_contents", root),
        "meta_nonce": "0" * 32,
        "body_nonce": "0" * 32,
    }
