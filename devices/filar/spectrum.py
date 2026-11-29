"""Native, control-driven frequency-ratio spectrum for the FILAR panel."""

import math

from devices.common.source_shell import obj, v
from devices.shard.build_hybrid import expression, lab as panel

from . import panel_layout as layout, reference


def octave_expression(partial: int) -> str:
    log_index = math.log2(partial - 1)
    return f"(1.0 + (SPREAD + (1.0 + BEND * 0.15) * {log_index:.10f}).exp2).log2"


def build(bindings: list[tuple[dict, dict]], expressions: list[dict]) -> dict:
    def point(x: float, y: float) -> dict:
        return obj(1806, "display_point_panel_item", {
            "offset_x#6500": v("Double", x),
            "offset_y#6501": v("Double", y),
            "is_interactive#6499": v("Bool", False),
            "show_modulated_value#6730": v("Bool", False),
        })

    def bind_value(target: dict, attribute: int, text: str) -> None:
        item = expression(text, target, bindings)
        panel.field(item, "attribute_id#6316", attribute)
        expressions.append(item)

    bars = []
    for partial in range(1, 65):
        generated = partial > layout.PARTIALS
        x = math.log2(partial)
        base, tip = point(x, 0.0), point(x, float(partial == 1))
        if partial > 1:
            position = octave_expression(partial)
            for endpoint in (base, tip):
                bind_value(endpoint, 6500, position)
        level = (f"TAIL*{reference.tail_level(partial, 1.0):.10f}"
                 if generated else f"H{partial:02}")
        weight = reference.rolloff_weight(partial)
        # Ramona cannot resolve negative double literals in this expression.
        height = f"({level}) / ((ROLLOFF * {math.log2(1 + weight):.10f}).exp2)" if weight else level
        bind_value(tip, 6501, height)
        bar = obj(1817, "display_line_painting_container", {
            "items#6221": v("ObjectList", [{"Object": base}, {"Object": tip}]),
            "color#6537": v("Int16", 11 if generated else 1),
            "line_width#7243": v("Double", 0.85 if generated else 1.5),
            "show_modulated_value#6731": v("Bool", False),
            "filled#11000": v("Bool", False),
        })
        bind_value(bar, 6309, f"({level})>0")
        bars.append({"Object": bar})

    return obj(1804, "display_panel_item", {
        "layout_settings#6226": v("Object", panel.grid_layout(*layout.SPECTRUM)),
        "tooltip_text#6867": v("String", "Bars: partial levels after Roll-off by ratio to the fundamental. Colors: summed output by frequency in Hz, newest at the bottom."),
        "items#6221": v("ObjectList", bars),
        "border_style#6228": v("Int16", 0),
        "x_min#6504": v("Double", 0.0), "x_max#6505": v("Double", float(layout.SPECTRUM_OCTAVES)),
        "x_domain#6506": v("Byte", 0), "x_unit#6507": v("Byte", 1),
        "y_min#6508": v("Double", 0.0), "y_max#6509": v("Double", 1.0),
        "y_domain#6510": v("Byte", 0), "y_unit#6511": v("Byte", 1),
        "left_margin_visible#10289": v("Bool", False),
        "right_margin_visible#10290": v("Bool", False),
        "top_margin_visible#10291": v("Bool", False),
        "bottom_margin_visible#10292": v("Bool", False),
        "can_scroll_and_zoom_x#13958": v("Bool", False),
        "can_scroll_and_zoom_y#13966": v("Bool", False),
    })
