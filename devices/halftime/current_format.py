"""Original current-format atoms required by the Halftime 6.1 graph."""
from __future__ import annotations

from devices.normalizer import current_format as common


v, obj = common.value, common.obj


def _port(*, note=False, output=False):
    fields = {
        "name#498": v("String", ""),
        "description#4741": v("String", ""),
        "decorated_name#499": v("String", (
            " Audio in (PARENT)" if output else " Audio out (PARENT)"
        ) if not note else " Note out"),
        "is_inport#500": v("Bool", output if not note else False),
        "is_optional#1384": v("Bool", False),
        "exclude_from_graph#7174": v("Bool", False),
    }
    if note:
        fields["oversampling#13326"] = v("Byte", 0)
        return obj(61, "note_port", fields)
    fields["channel_count#372"] = v("Byte", 3)
    fields["oversampling#13324"] = v("Byte", 0)
    return obj(242, "audio_port", fields)


def proxy(*, note=False):
    return obj(154, "proxy_in_port_component", {
        "settings#6194": v("Object", common.component_settings()),
        "port#301": v("Object", _port(note=note)),
    })


def audio_source():
    nested_proxy = proxy()
    connection = {"Object": obj(105, "inport_connection", {
        "source_component#248": v("Object", nested_proxy),
        "outport_index#249": v("Byte", 0),
        "unconnected_value#6443": v("Double", 0.0),
    })}
    return obj(2000, "audio_source_atom", {
        "settings#6194": v("Object", common.component_settings(connections=[connection])),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "port_color#10378": v("Int16", 999),
        "name#3639": v("String", "In"),
        "preset_identifier#3640": v("String", "IN"),
    })


def delay_compensation():
    return obj(1371, "delay_compensation_atom", {
        "settings#6194": v("Object", common.component_settings(connections=[
            {"Object": obj(105, "inport_connection", {
                "source_component#248": v("NullObject"),
                "outport_index#249": v("Byte", 0),
                "unconnected_value#6443": v("Double", 0.0),
            })}
        ])),
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
    })


def integer_bars(settings):
    return obj(394, "integer_value_atom", {
        "settings#6194": settings,
        "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0),
        "preset_identifier#701": v("String", "BARS"),
        "name#374": v("String", "Bars"),
        "short_name#821": v("String", "Bars"),
        "should_inherit_name#10561": v("Bool", False),
        "modulations_to_ignore#3826": v("String", ""),
        "value_type#702": v("Object", obj(143, "integer_value_type", {
            "min#345": v("Int32", 1),
            "max#346": v("Int32", 5),
            "default_value#6956": v("Int32", 1),
            "pixel_step_size#4724": v("Double", 0.08),
            "is_periodic#16666": v("Bool", False),
        })),
        "allow_automation#7489": v("Bool", True),
        "allow_modulation#7490": v("Bool", True),
        "value#828": v("Int32", 1),
    })
