"""Compile and rasterize Halftime's original shader with synthetic UI state.

The text overlay approximates native Bitwig labels for layout QA only. It is
not presented as a host screenshot or proof of Bitwig rendering behavior.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import struct
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load_builder():
    """Load the hybrid builder and its generated shader constants."""
    specification = importlib.util.spec_from_file_location("halftime_shader_qa_builder", HERE / "build_hybrid.py")
    if specification is None or specification.loader is None:
        raise RuntimeError("could not load Halftime hybrid builder")
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def run(output: Path) -> dict:
    """Render one neutral-Pitch synthetic state and return QA metadata."""
    import skia

    builder = load_builder()
    width, height = builder.WIDTH * 4, builder.HEIGHT * 4
    source = "uniform float3 iResolution;\n" + builder.shader_source()
    effect = skia.RuntimeEffect.MakeForShader(source)
    surface = skia.Surface(width, height)
    canvas = surface.getCanvas()
    # Resolution, Pitch 0, Bars 1, Fade 20 ms, Mix 100%, rotating/ready state.
    uniforms = (
        float(width), float(height), 1.0,
        0.5, 0.0, 15.0 / 95.0, 1.0,
        0.13, 1.0, 1.0, 0.25,
    )
    shader = effect.makeShader(skia.Data.MakeWithCopy(struct.pack("11f", *uniforms)))
    canvas.drawPaint(skia.Paint(Shader=shader))

    typeface = skia.Typeface.MakeFromName("Consolas", skia.FontStyle())
    small = skia.Font(typeface, 10.0)
    label_paint = skia.Paint(Color=skia.ColorSetRGB(196, 190, 178), AntiAlias=True)
    muted_paint = skia.Paint(Color=skia.ColorSetRGB(153, 146, 135), AntiAlias=True)
    for text, x, y, paint in (
        ("0", 53, 119, muted_paint),
        ("-12", 1, 139, muted_paint),
        ("-24", 1, 171, muted_paint),
        ("+12", 93, 139, muted_paint),
        ("+24", 93, 171, muted_paint),
        ("3", 165, 123, muted_paint),
        ("2", 125, 143, muted_paint),
        ("1", 125, 175, muted_paint),
        ("4", 201, 143, muted_paint),
        ("5", 201, 175, muted_paint),
        ("PITCH", 34, 203, label_paint),
        ("BARS", 150, 203, label_paint),
        ("MIX", 272, 203, label_paint),
        ("FADE", 382, 203, label_paint),
    ):
        canvas.drawString(text, x, y, small, paint)

    output.mkdir(parents=True, exist_ok=True)
    preview = output / "drawing-preview.png"
    surface.makeImageSnapshot().save(str(preview), skia.kPNG)
    report = {
        "schema": 1,
        "skiaPython": importlib.metadata.version("skia-python"),
        "shaderCompiled": True,
        "preview": str(preview),
        "state": {"pitchST": 0, "bars": 1, "fadeMs": 20, "mixPercent": 100, "playing": True},
        "nativeText": "approximation for layout QA",
        "bitwigHostAcceptance": "pending",
    }
    (output / "shader-qa.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "build" / "shader-qa")
    arguments = parser.parse_args()
    print(json.dumps(run(arguments.out.resolve()), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
