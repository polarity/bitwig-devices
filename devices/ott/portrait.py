"""Turn the user-supplied Claes portrait into deterministic embedded SkSL."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import zlib


ASSET_SHA256 = "8838c0ba82269e5a5b47d06d861bd006c474714fa94b571cede1b50af712a5d6"
SOURCE_SIZE = 32
BITMAP_SIZE = 16
PALETTE_SIZE = 16


def _paeth(a: int, b: int, c: int) -> int:
    estimate = a + b - c
    distances = abs(estimate - a), abs(estimate - b), abs(estimate - c)
    return (a, b, c)[distances.index(min(distances))]


def read_rgba_png(path: Path) -> list[tuple[int, int, int, int]]:
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != ASSET_SHA256:
        raise ValueError("Claes portrait SHA-256 does not match the reviewed asset")
    if payload[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Claes portrait is not a PNG")
    offset, compressed = 8, bytearray()
    width = height = None
    while offset < len(payload):
        length = struct.unpack(">I", payload[offset:offset + 4])[0]
        kind = payload[offset + 4:offset + 8]
        data = payload[offset + 8:offset + 8 + length]
        offset += length + 12
        if kind == b"IHDR":
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", data)
            if (width, height, depth, color, compression, filtering, interlace) != (32, 32, 8, 6, 0, 0, 0):
                raise ValueError("Claes portrait must remain 32 x 32 RGBA8, non-interlaced")
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            break
    raw = zlib.decompress(compressed)
    stride, previous, pixels, cursor = width * 4, bytearray(width * 4), [], 0
    for _ in range(height):
        filter_type, cursor = raw[cursor], cursor + 1
        scan = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        for x in range(stride):
            left = scan[x - 4] if x >= 4 else 0
            above = previous[x]
            upper_left = previous[x - 4] if x >= 4 else 0
            predictor = (0, left, above, (left + above) // 2, _paeth(left, above, upper_left))[filter_type]
            scan[x] = (scan[x] + predictor) & 255
        pixels.extend(tuple(scan[x:x + 4]) for x in range(0, stride, 4))
        previous = scan
    return pixels


def _downsample(pixels: list[tuple[int, int, int, int]]) -> list[tuple[float, float, float, float]]:
    result = []
    for y in range(BITMAP_SIZE):
        for x in range(BITMAP_SIZE):
            block = [pixels[(y * 2 + dy) * SOURCE_SIZE + x * 2 + dx] for dy in range(2) for dx in range(2)]
            alpha = sum(pixel[3] for pixel in block) / (4 * 255)
            if alpha <= 0.035:
                result.append((0.0, 0.0, 0.0, 0.0))
                continue
            weight = sum(pixel[3] for pixel in block)
            rgb = [sum(pixel[channel] * pixel[3] for pixel in block) / (255 * weight) for channel in range(3)]
            result.append((*rgb, alpha))
    return result


def _feature(pixel: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    r, g, b, a = pixel
    return r * a, g * a, b * a, a * 0.7


def _distance(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def quantize(pixels: list[tuple[float, float, float, float]]):
    opaque = [pixel for pixel in pixels if pixel[3] > 0.035]
    features = [_feature(pixel) for pixel in opaque]
    mean = tuple(sum(value[i] for value in features) / len(features) for i in range(4))
    centers = [max(features, key=lambda value: (_distance(value, mean), value))]
    while len(centers) < PALETTE_SIZE - 1:
        centers.append(max(features, key=lambda value: (min(_distance(value, center) for center in centers), value)))
    assignments = []
    for _ in range(24):
        assignments = [min(range(len(centers)), key=lambda i: (_distance(value, centers[i]), i)) for value in features]
        updated = []
        for index, center in enumerate(centers):
            members = [value for value, assigned in zip(features, assignments) if assigned == index]
            updated.append(tuple(sum(value[i] for value in members) / len(members) for i in range(4)) if members else center)
        if updated == centers:
            break
        centers = updated
    palette = [(0.0, 0.0, 0.0, 0.0)]
    for index in range(len(centers)):
        members = [pixel for pixel, assigned in zip(opaque, assignments) if assigned == index]
        alpha = sum(pixel[3] for pixel in members) / len(members)
        weights = sum(pixel[3] for pixel in members)
        palette.append(tuple(sum(pixel[channel] * pixel[3] for pixel in members) / weights for channel in range(3)) + (alpha,))
    indices, opaque_cursor = [], 0
    for pixel in pixels:
        if pixel[3] <= 0.035:
            indices.append(0)
        else:
            indices.append(assignments[opaque_cursor] + 1)
            opaque_cursor += 1
    return palette, indices


def generate(path: Path) -> str:
    palette, indices = quantize(_downsample(read_rgba_png(path)))
    words = []
    for y in range(BITMAP_SIZE):
        row = indices[y * BITMAP_SIZE:(y + 1) * BITMAP_SIZE]
        for start in (0, 6, 12):
            word = sum(value << (4 * offset) for offset, value in enumerate(row[start:start + 6]))
            words.append(word)
    lines = ["// Generated deterministically from the reviewed user-supplied Claes portrait.",
             "float4 claesPalette(int index) {"]
    for index, color in enumerate(palette[1:], 1):
        lines.append(f"    if (index == {index}) return float4({color[0]:.6f}, {color[1]:.6f}, {color[2]:.6f}, {color[3]:.6f});")
    lines.extend(["    return float4(0.);", "}", "float claesWord(int index) {"])
    for index, word in enumerate(words):
        lines.append(f"    if (index == {index}) return {float(word):.1f};")
    lines.extend(["    return 0.;", "}", "float4 claesPortrait(float2 point) {",
                  "    if (point.x < 0. || point.y < 0. || point.x >= 24. || point.y >= 24.) return float4(0.);",
                  "    int x = int(floor(point.x * 0.6666667));",
                  "    int y = int(floor(point.y * 0.6666667));",
                  "    int group = x / 6;", "    int offset = x - group * 6;",
                  "    float divisor = offset == 0 ? 1. : (offset == 1 ? 16. : (offset == 2 ? 256. : (offset == 3 ? 4096. : (offset == 4 ? 65536. : 1048576.))));",
                  "    int index = int(mod(floor(claesWord(y * 3 + group) / divisor), 16.));",
                  "    return claesPalette(index);", "}"])
    return "\n".join(lines) + "\n"
