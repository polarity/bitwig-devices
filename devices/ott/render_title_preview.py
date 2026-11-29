"""Render the actual OTT header shader at 200% without launching Bitwig."""
from pathlib import Path
import struct

import skia
import build


def main():
    source = build.shader_source().replace('half4 main(float2 fragCoord)', 'half4 panelMain(float2 fragCoord)')
    source += '\nhalf4 main(float2 p) { return panelMain(p / 2.); }\n'
    effect = skia.RuntimeEffect.MakeForShader('uniform float3 iResolution;\n' + source)
    uniforms = skia.Data.MakeWithCopy(struct.pack('11f',720.,212.,1.,0.,0.,0.,1.,-40.,-30.,.4,.4))
    surface = skia.Surface.MakeRasterN32Premul(488,56)
    surface.getCanvas().drawPaint(skia.Paint(Shader=effect.makeShader(uniforms)))
    path = build.HERE/'build/title-preview.png'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(bytes(surface.makeImageSnapshot().encodeToData()))
    print(path)


if __name__ == '__main__':
    main()
