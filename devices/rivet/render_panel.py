"""Headlessly rasterize Rivet's authoritative procedural SkSL surface."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct

import skia
from panel_layout import HEIGHT, WIDTH, shader_geometry


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def render(output: Path) -> dict:
    dividers, rails = shader_geometry()
    source = "uniform float3 iResolution;\n" + (
        (HERE / "panel.sksl").read_text(encoding="utf-8")
        .replace("/* SECTION_DIVIDERS */", dividers)
        .replace("/* SECTION_RAILS */", rails)
    )
    effect = skia.RuntimeEffect.MakeForShader(source)
    output.mkdir(parents=True, exist_ok=True)
    previews: list[str] = []
    for scale in (1.0, 1.25, 1.5):
        width = round(WIDTH * 4 * scale)
        height = round(HEIGHT * 4 * scale)
        surface = skia.Surface.MakeRasterN32Premul(width, height)
        uniforms = skia.Data.MakeWithCopy(struct.pack("3f", float(width), float(height), 1.0))
        shader = effect.makeShader(uniforms)
        surface.getCanvas().drawPaint(skia.Paint(Shader=shader))
        path = output / f"panel-{round(scale * 100)}.png"
        path.write_bytes(bytes(surface.makeImageSnapshot().encodeToData()))
        previews.append(str(path))
    report = {
        "schema": 1,
        "shaderCompiled": True,
        "scales": [100, 125, 150],
        "previews": previews,
        "nativeControls": "not rasterized; their artifact rectangles are checked by device_preflight.py",
        "bitwigHostAcceptance": "pending",
    }
    (output / "panel-render.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "build/panel-renders")
    arguments = parser.parse_args()
    print(json.dumps(render(arguments.out.resolve()), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
