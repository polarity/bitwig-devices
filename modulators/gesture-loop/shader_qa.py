"""Compile and rasterize Gesture Loop's original shader with synthetic state.

The knob and toggle overlays approximate native Bitwig items for layout QA
only. The output is not a host screenshot and proves nothing about Bitwig's
rendering of a drawing surface inside a modulator.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import struct
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCALE = 3  # output pixels per design pixel


def load_builder():
    specification = importlib.util.spec_from_file_location("gesture_loop_shader_qa_builder", HERE / "build.py")
    if specification is None or specification.loader is None:
        raise RuntimeError("could not load the Gesture Loop builder")
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def run(output: Path) -> dict:
    """Render an idle/looping state and a recording state side by side."""
    import skia

    builder = load_builder()
    panel_items, _, _ = builder.editor_contracts()
    surface_item = panel_items["surface"]
    unit = builder.DESIGN_SCALE * SCALE
    width, height = surface_item["width"] * unit, surface_item["height"] * unit
    source = "uniform float3 iResolution;\n" + builder.shader_source(panel_items)
    effect = skia.RuntimeEffect.MakeForShader(source)
    states = (("looping", 0.0, 0.62), ("recording", 1.0, 0.35))
    gap = unit
    surface = skia.Surface(width * len(states) + gap * (len(states) - 1), height)
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorSetRGB(58, 58, 58))
    ink = skia.Paint(Color=skia.ColorSetRGB(214, 214, 214), AntiAlias=True,
                     Style=skia.Paint.kStroke_Style, StrokeWidth=SCALE * 1.3)
    face = skia.Paint(Color=skia.ColorSetRGB(72, 72, 72), AntiAlias=True)

    def rect(item: dict) -> tuple[float, float, float, float]:
        return ((item["x"] - surface_item["x"]) * unit, (item["y"] - surface_item["y"]) * unit,
                item["width"] * unit, item["height"] * unit)

    for index, (_, recording, level) in enumerate(states):
        uniforms = (float(width), float(height), 1.0,
                    recording, 0.0, 0.0, 0.0,
                    level, 0.0, 0.0, 0.0)
        shader = effect.makeShader(skia.Data.MakeWithCopy(struct.pack("11f", *uniforms)))
        canvas.save()
        canvas.translate(index * (width + gap), 0)
        canvas.drawRect(skia.Rect.MakeWH(width, height), skia.Paint(Shader=shader))
        x, y, w, h = rect(panel_items["macro"])
        canvas.drawCircle(x + w / 2, y + h / 2, min(w, h) * 0.36, face)
        canvas.drawCircle(x + w / 2, y + h / 2, min(w, h) * 0.44, ink)
        x, y, w, h = rect(panel_items["bipolar"])
        canvas.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), SCALE * 3, SCALE * 3, face)
        canvas.drawLine(x + w * .3, y + h * .38, x + w * .7, y + h * .38, ink)
        canvas.drawLine(x + w * .5, y + h * .2, x + w * .5, y + h * .56, ink)
        canvas.drawLine(x + w * .3, y + h * .76, x + w * .7, y + h * .76, ink)
        x, y, w, h = rect(panel_items["mapping"])
        blue = skia.Paint(Color=skia.ColorSetRGB(90, 176, 240), AntiAlias=True,
                          Style=skia.Paint.kStroke_Style, StrokeWidth=SCALE * 1.6)
        mid = y + h / 2
        canvas.drawCircle(x + w * .28, mid, SCALE * 3, blue)
        canvas.drawLine(x + w * .40, mid, x + w * .78, mid, blue)
        canvas.drawLine(x + w * .66, mid - SCALE * 3, x + w * .78, mid, blue)
        canvas.drawLine(x + w * .66, mid + SCALE * 3, x + w * .78, mid, blue)
        canvas.restore()

    output.mkdir(parents=True, exist_ok=True)
    preview = output / "drawing-preview.png"
    surface.makeImageSnapshot().save(str(preview), skia.kPNG)
    return {"preview": str(preview), "states": [name for name, _, _ in states],
            "designSize": [surface_item["width"] * builder.DESIGN_SCALE,
                           surface_item["height"] * builder.DESIGN_SCALE],
            "nativeOverlays": "approximated"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "build" / "shader-qa")
    args = parser.parse_args()
    print(json.dumps(run(args.out.resolve()), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
