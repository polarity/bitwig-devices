"""Original native jack, control and panel constructors for Grid modules."""

from dataclasses import dataclass

from devices.common.panel_helpers import connection, grid_layout, obj, value as v


SIGNAL_COLOR = 998
GRID_INSPECTOR_WIDTH = 39


@dataclass(frozen=True)
class Jack:
    identifier: str
    name: str
    color: int = SIGNAL_COLOR
    default: float = 0.0


def owned(items):
    return v("ObjectList", [{"Object": item} for item in items])


def connected(source, default=0.0):
    entry = connection()
    entry["Object"]["fields"]["source_component#248"] = v("Object", source)
    entry["Object"]["fields"]["unconnected_value#6443"] = v("Double", default)
    return entry


def constant(default):
    entry = connection()
    entry["Object"]["fields"]["unconnected_value#6443"] = v("Double", float(default))
    return entry


def settings(x, y, inputs=(), *, polyphonic=True):
    return v("Object", obj(236, "component_settings", {
        "desktop_settings#612": v("Object", obj(17, "desktop_settings", {
            "x#17": v("Int16", x), "y#18": v("Int16", y),
            "color#19": v("Color", [0.5, 0.5, 0.5, 1.0]),
        })),
        "inport_connections#614": v("ObjectList", list(inputs)),
        "is_polyphonic#615": v("Bool", polyphonic),
    }))


def jack_atom(jack, x, y, source=None):
    fields = {"settings#6194": settings(x, y, [connected(source)] if source else []),
              "channel_count#607": v("Byte", 6), "oversampling#608": v("Byte", 0),
              "port_color#10378": v("Int16", jack.color)}
    if source:
        return obj(2000, "audio_source_atom", fields | {
            "name#3639": v("String", jack.name), "preset_identifier#3640": v("String", jack.identifier),
        })
    return obj(2002, "audio_destination_atom", fields | {
        "name#7123": v("String", jack.name), "preset_identifier#7124": v("String", jack.identifier),
        "default_value#7234": v("Double", jack.default), "colorize_from_source#10380": v("Bool", False),
    })


def control(identifier, name, x, default, *, minimum=0.0, maximum=1.0, unit=1, smoothing=True):
    switch = isinstance(default, bool)
    if switch:
        kind = obj(198, "boolean_value_type", {
            "icon_name#4755": v("String", ""), "default_value#6957": v("Bool", default),
        })
    else:
        kind = obj(123, "decimal_value_type", {
            "min#292": v("Double", minimum), "max#293": v("Double", maximum),
            "default_value#891": v("Double", default), "domain#294": v("Byte", 0),
            "engine_domain#295": v("Byte", 0), "value_origin#3014": v("Byte", 3),
            "pixel_step_size#1988": v("Double", -1.0), "unit#296": v("Byte", unit),
            "parameter_smoothing#4433": v("Bool", smoothing), "allow_automation_curves#4434": v("Bool", True),
        })
    return obj(87 if switch else 289, "boolean_value_atom" if switch else "decimal_value_atom", {
        "settings#6194": settings(x, 184), "channel_count#607": v("Byte", 0),
        "oversampling#608": v("Byte", 0), "preset_identifier#701": v("String", identifier),
        "name#374": v("String", name), "short_name#821": v("String", ""),
        "should_inherit_name#10561": v("Bool", False), "value_type#702": v("Object", kind),
        "allow_automation#7489": v("Bool", True), "allow_modulation#7490": v("Bool", True),
        **({"value#210": v("Bool", default)} if switch else {"value#712": v("Double", default)}),
    })


def panel_item(class_id, class_name, rect, fields):
    return obj(class_id, class_name, {
        "layout_settings#6226": v("Object", grid_layout(*rect)),
        "is_visible#6309": v("Bool", True), "is_enabled#6310": v("Bool", True),
        **fields,
    })


def help_fields(strings, key, location=4):
    return {
        "help_id#10543": v("String", key),
        "help_location#10546": v("Byte", location),
        "tooltip_text#6867": v("String", strings[f"{key}.desc"]),
    }


