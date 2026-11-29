"""Render offline device panel previews and manage project preview images.

Previews are drawn from the built artifact, decoded with the repository's
bounded document codec, without Bitwig or installation assets. Native controls
are drawn from their stored values in a style calibrated against Bitwig
screenshots. Runtime displays may use an explicitly defined example state. This is not a host
screenshot. Requires skia-python and, for the closest label match, the Lato font.
"""
from __future__ import annotations

import argparse
from functools import cache
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

try:  # Rendering needs skia-python; project and screenshot helpers do not.
    import skia
except ImportError:  # pragma: no cover - depends on the local environment
    skia = None


ROOT = Path(__file__).resolve().parents[1]
GRID = 4      # Bitwig panel units are 4 logical pixels at 100 % zoom.
ZOOM = 1.5    # Matches the 150 % zoom of the bundled Bitwig screenshots.
# Frozen display-only state: no DSP, transport simulation or captured audio.
STATE = {
    'normalizer': [[.5, 22 / 36, 23.9 / 24, 1], [0, 0, 0, 0]],
    'halftime': [[.5, 0, 15 / 95, 1], [0, 0, 0, .25]],
    # Example take, playback at 34%, loop bounds at 25% and 75%, six seconds captured.
    'audio-buffer': [[0x59D531, 0x7C6813, 88 * 65536 + 0x2461, 32 + 128 * 95 + 16384 * 60],
                     [1.911, 2.581, .959, .867]],
    # Eight packed slices, stopped transport, 4 beats and a 1/16 grid.
    'stutter': [[2 + 4096 * 1282, 266 + 4096 * 1578, 786 + 4096 * 1850, 1050 + 4096 * 1978],
                [-1, 7, 0, 0]],
    # 22 packed samples of a 2:1 Lissajous figure, with green phosphor.
    'vectorscope': [[10709035, 13851642, 15310376, 14446156], [11357321, 7543075, 3900793, 1966703],
                    [2130322, 4514567, 8566300, 0]],
}


def rgb(value):
    return skia.ColorSetRGB((value >> 16) & 255, (value >> 8) & 255, value & 255)


# Colours sampled from the bundled Orbit and OTT Bitwig screenshots.
BACKGROUND = rgb(0x16191C)
TEXT = rgb(0xE9EBEC)
DIM_TEXT = rgb(0xA4A9AD)
KNOB_TOP, KNOB_BOTTOM = rgb(0x4A4C4E), rgb(0x2A2C2E)
KNOB_RIM = rgb(0x1C1E20)
TRACK = rgb(0x3C4044)
VALUE = rgb(0x9C9C9C)
BUTTON = rgb(0x5C5C5C)
BUTTON_OFF = rgb(0x464646)
SELECTED = rgb(0xF4F4F4)
FIELD = rgb(0x24272A)
FIELD_LINE = rgb(0x3A3E42)
SLIDER = rgb(0x8E9194)


def field(obj, number, default=None):
    for key, value in (obj or {}).get('fields', {}).items():
        if key.split('#')[-1] == str(number):
            return value.get('value', default)
    return default


def objects(obj):
    yield obj
    for entry in obj.get('fields', {}).values():
        if entry.get('type') == 'Object':
            yield from objects(entry['value'])
        elif entry.get('type') == 'ObjectList':
            for item in entry['value']:
                if 'Object' in item:
                    yield from objects(item['Object'])


def decimal_state(model):
    """Return (value, minimum, maximum) for a decimal atom."""
    value_type = field(model, 702) or {}
    low, high = float(field(value_type, 292, 0)), float(field(value_type, 293, 1))
    value = float(field(model, 712, field(value_type, 891, low)) or 0)
    return value, low, high


def choices(model):
    """Return (item names, selected index) for an indexed atom."""
    value_type = field(model, 702) or {}
    names = [field(entry['Object'], 651, '') for entry in field(value_type, 393, []) if 'Object' in entry]
    selected = field(model, 457, field(value_type, 6958, 0)) or 0
    return names, int(selected)


def formatted(model):
    value, _, _ = decimal_state(model)
    text = f'{value:.2f}' if abs(value) < 100 and value != int(value) else f'{value:g}'
    return text


class Painter:
    def __init__(self, canvas):
        self.canvas = canvas
        style = skia.FontStyle.Bold()
        self.face = skia.Typeface.MakeFromName('Lato', style)
        if self.face.getFamilyName() != 'Lato':
            self.face = skia.Typeface.MakeFromName('Arial', style)
        self.plain = skia.Typeface.MakeFromName(self.face.getFamilyName(), skia.FontStyle())

    def paint(self, color, stroke=None):
        paint = skia.Paint(Color=color, AntiAlias=True)
        if stroke:
            paint.setStyle(skia.Paint.kStroke_Style)
            paint.setStrokeWidth(stroke)
            paint.setStrokeCap(skia.Paint.kRound_Cap)
        return paint

    def text(self, label, x, y, w, h, color=TEXT, size=10, align=1, bold=True):
        label = str(label).replace('\n', ' ').strip()
        if not label or w <= 2:
            return
        font = skia.Font(self.face if bold else self.plain, min(size, max(6, h * .8)))
        font.setSubpixel(True)
        while font.measureText(label) > w - 2 and font.getSize() > 6:
            font.setSize(font.getSize() - .25)
        while font.measureText(label) > w - 2 and len(label) > 1:
            label = label[:-1]
        width = font.measureText(label)
        left = x + 1 if align == 0 else x + w - width - 1 if align == 2 else x + (w - width) / 2
        metrics = font.getMetrics()
        baseline = y + h / 2 - (metrics.fAscent + metrics.fDescent) / 2
        self.canvas.drawString(label, left, baseline, font, self.paint(color))

    def box(self, x, y, w, h, color, radius=2, line=None):
        rect = skia.Rect.MakeXYWH(x + .5, y + .5, w - 1, h - 1)
        self.canvas.drawRoundRect(rect, radius, radius, self.paint(color))
        if line is not None:
            self.canvas.drawRoundRect(rect, radius, radius, self.paint(line, 1))

    def knob(self, x, y, w, h, model, title):
        value, low, high = decimal_state(model)
        title_h = 12 if title else 0
        size = min(w, h - title_h)
        radius = size * .42
        cx, cy = x + w / 2, y + (h - title_h) / 2
        ring = radius * 1.12
        bounds = skia.Rect.MakeLTRB(cx - ring, cy - ring, cx + ring, cy + ring)
        stroke = max(1.5, radius * .13)
        start, sweep = 135, 270
        self.canvas.drawArc(bounds, start, sweep, False, self.paint(TRACK, stroke))
        span = high - low or 1
        position = min(1, max(0, (value - low) / span))
        origin = min(1, max(0, (0 - low) / span)) if low < 0 < high else 0
        a, b = sorted((origin, position))
        if b - a > .005:
            self.canvas.drawArc(bounds, start + sweep * a, sweep * (b - a), False, self.paint(VALUE, stroke))
        body = skia.Paint(AntiAlias=True, Shader=skia.GradientShader.MakeLinear(
            [skia.Point(cx, cy - radius), skia.Point(cx, cy + radius)], [KNOB_TOP, KNOB_BOTTOM]))
        self.canvas.drawCircle(cx, cy, radius, body)
        self.canvas.drawCircle(cx, cy, radius, self.paint(KNOB_RIM, 1))
        angle = math.radians(start + sweep * position)
        inner, outer = radius * .35, radius * .92
        self.canvas.drawLine(cx + math.cos(angle) * inner, cy + math.sin(angle) * inner,
                             cx + math.cos(angle) * outer, cy + math.sin(angle) * outer,
                             self.paint(SELECTED, max(1.5, radius * .14)))
        if title:
            self.text(title, x, y + h - title_h, w, title_h)

    def popup(self, x, y, w, h, model):
        names, selected = choices(model)
        self.box(x, y, w, h, FIELD, 2, FIELD_LINE)
        arrow = min(h * .35, 4)
        ax, ay = x + w - arrow - 4, y + h / 2
        path = skia.Path()
        path.moveTo(ax - arrow, ay - arrow / 2)
        path.lineTo(ax + arrow, ay - arrow / 2)
        path.lineTo(ax, ay + arrow / 2)
        path.close()
        self.canvas.drawPath(path, self.paint(DIM_TEXT))
        label = names[selected] if 0 <= selected < len(names) else field(model, 374, '')
        self.text(label, x + 3, y, w - arrow * 2 - 8, h, size=9, align=0, bold=False)

    def button_group(self, x, y, w, h, model, horizontal):
        names, selected = choices(model)
        if not names:
            return
        count = len(names)
        for index, name in enumerate(names):
            if horizontal:
                cell = (x + w * index / count, y, w / count, h)
            else:
                cell = (x, y + h * index / count, w, h / count)
            on = index == selected
            self.box(*cell, SELECTED if on else BUTTON_OFF, 1.5)
            self.text(name, *cell, color=rgb(0x1A1A1A) if on else TEXT, size=9, bold=False)

    def button(self, x, y, w, h, title, on=False):
        self.box(x, y, w, h, SELECTED if on else BUTTON, 2)
        self.text(title, x, y, w, h, color=rgb(0x1A1A1A) if on else TEXT, size=9)

    def number(self, x, y, w, h, item, model):
        text = field(item, 10034) or ''
        if not text:
            value_type = field(model, 702) or {}
            if value_type.get('class_name') == 'integer_value_type':
                text = f'{field(value_type, 819, "")}{field(model, 828, 0)}{field(value_type, 820, "")}'
            elif value_type.get('class_name') == 'decimal_value_type':
                text = str(round(decimal_state(model)[0])) if field(item, 10294, False) else formatted(model)
        if field(item, 6581):
            value, low, high = decimal_state(model)
            fraction = min(1, max(0, (value - low) / ((high - low) or 1)))
            self.box(x, y, w, h, FIELD)
            self.box(x, y, w * fraction, h, BUTTON_OFF)
        self.text(text, x, y, w, h, size=10, align=field(item, 10029, 1) or 1, bold=False)

    def slider(self, x, y, w, h, model, horizontal):
        value, low, high = decimal_state(model)
        fraction = min(1, max(0, (value - low) / ((high - low) or 1)))
        self.box(x, y, w, h, FIELD, 1)
        inset = 1
        if horizontal:
            self.box(x + inset, y + inset, (w - inset * 2) * fraction, h - inset * 2, SLIDER, 1)
        else:
            filled = (h - inset * 2) * fraction
            self.box(x + inset, y + h - inset - filled, w - inset * 2, filled, SLIDER, 1)

    def image(self, x, y, w, h, svg):
        stream = skia.MemoryStream(svg.encode('utf-8'))
        dom = skia.SVGDOM.MakeFromStream(stream)
        if dom is None:
            return
        size = dom.containerSize()
        width, height = size.width() or w, size.height() or h
        scale = min(w / width, h / height)
        self.canvas.save()
        self.canvas.translate(x + (w - width * scale) / 2, y + (h - height * scale) / 2)
        self.canvas.scale(scale, scale)
        dom.render(self.canvas)
        self.canvas.restore()


def shader(canvas, slug, model, x, y, w, h, *, tile_count=0):
    source = field(model, 16316)
    if not source:
        raise ValueError(f'{slug}: drawing surface has no original shader')
    resolution_size = 2 if slug == 'prism' else 3
    if not re.search(r'uniform\s+\w+\s+iResolution\s*;', source):
        source = f'uniform float{resolution_size} iResolution;\n' + source
    effect = skia.RuntimeEffect.MakeForShader(source)
    if effect is None:
        raise ValueError(f'{slug}: original shader did not compile')
    builder = skia.RuntimeShaderBuilder(effect)
    state = STATE.get(slug, [])
    if slug == 'sonogram':
        tile = int(field(model, 701).rsplit('_', 1)[-1])
        frequency_tiles, age_sections = {6: (6, 1), 12: (6, 2), 16: (8, 2), 24: (8, 3), 48: (12, 4)}[tile_count]
        state = sonogram_demo(tile, frequency_tiles, age_sections)
    elif slug == 'vectorscope' and field(model, 701, '').startswith('VECTORSCOPE_PHOSPHOR_'):
        tile = int(field(model, 701).rsplit('_', 1)[-1])
        state = vectorscope_demo(math.isqrt(tile_count), colored='historyColor(' in source,
                                 packed_mask='packedMask(' in source)[tile]
    for uniform in effect.uniforms():
        name = uniform.name
        if name == 'iResolution':
            builder.setUniform(name, [w, h, 1][:resolution_size])
        elif name in ('audioLow', 'audioMedium', 'audioHigh'):
            index = ('audioLow', 'audioMedium', 'audioHigh').index(name)
            builder.setUniform(name, state[index] if index < len(state) else [0, 0, 0, 0])
        else:
            raise ValueError(f'{slug}: unsupported shader uniform {name}')
    canvas.save()
    canvas.translate(x, y)
    canvas.clipRect(skia.Rect.MakeWH(w, h))
    canvas.drawPaint(skia.Paint(Shader=builder.makeShader()))
    canvas.restore()


@cache
def vectorscope_demo(tiles_per_axis, *, colored=False, packed_mask=False):
    """Pack decaying snapshots of a moving Lissajous figure for all tiles."""
    tile_width, tile_height = (16, 16) if packed_mask else (12, 11)
    width, height = tile_width * tiles_per_axis, tile_height * tiles_per_axis
    energy = [[0.0] * width for _ in range(height)]
    frame_samples = 110 * tiles_per_axis
    for age in range(5):
        amplitude = .83 - .065 * age
        rotation = .06 + .27 * age
        cosine, sine = math.cos(rotation), math.sin(rotation)
        for step in range(frame_samples):
            angle = math.tau * step / frame_samples
            x = amplitude * math.sin(2 * angle + .43 + .41 * age)
            y = amplitude * math.sin(angle)
            column = (x * cosine - y * sine + 1) * (width - 1) * .5
            row = (1 - x * sine - y * cosine) * (height - 1) * .5
            left, top = math.floor(column), math.floor(row)
            for cell_y in (top, top + 1):
                for cell_x in (left, left + 1):
                    weight = (1 - abs(cell_x - column)) * (1 - abs(cell_y - row))
                    energy[cell_y][cell_x] += .115 * .62 ** age * weight
    tiles = []
    bayer = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
    for top in range(0, height, tile_height):
        for left in range(0, width, tile_width):
            if packed_mask:
                bits = sum(
                    1 << (y * 16 + x)
                    for y in range(16) for x in range(16)
                    if energy[top + y][left + x] >= max(.025, .65 * ((bayer[y % 4][x % 4] + .5) / 16) ** 2)
                )
                words = [(bits >> (24 * index)) & 0xffffff for index in range(11)]
            else:
                words = [
                    sum(sum(value >= threshold for threshold in (.075, .25, .54)) << (2 * index)
                        for index, value in enumerate(row[left:left + tile_width]))
                    for row in energy[top:top + tile_height]
                ]
            # RGB code 12 is green in each of the four chroma samples.
            words.append(1 + 12 * (1 + 64 + 4096 + 262144) if colored else 0)
            tiles.append([words[index:index + 4] for index in (0, 4, 8)])
    return tiles


def sonogram_demo(index, frequency_tiles, age_sections):
    """Pack an illustrative rising three-note sequence into the drawing uniforms."""
    section, tile = divmod(index, frequency_tiles)
    columns = 24 * age_sections
    band_scale = frequency_tiles / 8

    def level(band, age):
        column = columns - 1 - age - 24 * section
        root = round((6 + column // (columns // 4) * 3) * band_scale)
        harmonic = (7, 5, 4, 3, 2)
        for offset, brightness in zip((0, 3, 5, 8, 11), harmonic, strict=True):
            if band == root + round(offset * band_scale):
                return brightness - (column % 8 // 4)
        return 1 if column % 12 < 2 and band >= root else 0

    words = [sum(level(band, start + digit) << (3 * digit) for digit in range(8))
             for band in range(tile * 4, tile * 4 + 4) for start in (0, 8, 16)]
    return [words[index:index + 4] for index in (0, 4, 8)]


def panel_items(container, refs, width, height, x_offset=0, y_offset=0, *, hidden=frozenset()):
    """Lay out supported items in logical panel pixels."""
    children = []
    for entry in field(container, 6221, []) or []:
        item = entry.get('Object') or refs.get(entry.get('ObjectRef'))
        if item and id(item) not in hidden and field(item, 6309, True) is not False:
            children.append((item, field(item, 6226)))

    boxed = container['class_id'] == 1679
    horizontal = field(container, 6209, False)
    flag, dimension, available = (7552, 6217, width) if horizontal else (7553, 6218, height)
    extra = 0
    if boxed:
        count = sum(bool(field(layout, flag, False)) for _, layout in children)
        if count:
            minimum = sum(float(field(layout, dimension, 0)) * GRID for _, layout in children)
            extra = max(0, available - minimum) / count

    for item, layout in children:
        x, y, w, h = [float(field(layout, key, 0)) * GRID for key in (6215, 6216, 6217, 6218)]
        if boxed:
            if horizontal:
                w += extra if field(layout, 7552, False) else 0
                h = max(h, height) if field(layout, 7553, False) else h
            else:
                h += extra if field(layout, 7553, False) else 0
                w = max(w, width) if field(layout, 7552, False) else w
        if container['class_id'] == 1802 and item['class_id'] == 5517:
            w, h = max(w, width), max(h, height)
        if container['class_id'] == 1802 and item['class_id'] == 1679:
            w, h = max(w, width), max(h, height)
        if container['class_id'] == 3405 and item['class_id'] in (1683, 5517) and (layout or {}).get('class_id') == 1803:
            # Stack-sized button artwork and captions share the allocated cell.
            w, h = max(w, width), max(h, height)
        x += x_offset
        y += y_offset
        if layout:
            yield item, x, y, w, h
        if item['class_id'] in (1679, 1681, 1802, 3405):
            yield from panel_items(item, refs, w, h, x, y, hidden=hidden)
        if boxed:
            x_offset += w if horizontal else 0
            y_offset += 0 if horizontal else h


def render(slug, document, *, panel_name=None):
    if skia is None:
        raise RuntimeError('skia-python is not installed; use the repository .venv')
    owned = list(objects(document['body']))
    refs = dict(enumerate(owned, 1))
    tile_prefix = {'vectorscope': 'VECTORSCOPE_PHOSPHOR_', 'sonogram': 'SONOGRAM_TILE_'}.get(slug)
    tile_count = sum(str(field(item, 701, '')).startswith(tile_prefix) for item in owned) if tile_prefix else 0
    panels = [obj for obj in owned if obj['class_id'] == 1680]
    detail = field(document['body'], 6695)
    detail = refs.get(detail) if isinstance(detail, int) else detail
    if panel_name:
        panel = next(obj for obj in panels if field(obj, 6211) == panel_name)
    elif document['body']['class_id'] == 1735 and detail and detail.get('class_id') == 1680:
        panel = detail
    else:
        panel = panels[0]
    width, height = field(panel, 6232) * GRID, field(panel, 6233) * GRID
    surface = skia.Surface(round(width * ZOOM), round(height * ZOOM))
    canvas = surface.getCanvas()
    canvas.scale(ZOOM, ZOOM)
    canvas.clear(BACKGROUND)
    painter = Painter(canvas)
    root = field(panel, 6212)
    if document['body']['class_id'] == 1904:
        if field(root, 6245) == 0:
            canvas.clear(rgb(0x3B3B3B))
        for flag, y, color in ((10213, 0, 0x24FFFFFF), (10214, height, 0x65000000)):
            if field(root, flag, False):
                mid = y + (0.4 * height if y == 0 else -0.4 * height)
                gradient = skia.GradientShader.MakeLinear(
                    [skia.Point(0, y), skia.Point(0, mid)], [color, color & 0xFFFFFF],
                )
                canvas.drawRect(skia.Rect.MakeLTRB(0, min(y, mid), width, max(y, mid)),
                                skia.Paint(Shader=gradient))
        if field(root, 6243, False):
            painter.text(field(root, 6242, ''), 0, 0, width, 5 * GRID, color=DIM_TEXT)

    # Indexed tab expressions select the active head/band in stacked editors.
    choices_by_id = {field(o, 701): field(o, 457) for o in owned if o['class_id'] == 180}
    hidden = set()
    for entry in field(panel, 6277, []):
        expression = entry.get('Object') or refs.get(entry.get('ObjectRef'), {})
        if field(expression, 6316) != 6309:
            continue
        match = re.fullmatch(r'(\w+)\s*(==|!=)\s*(\d+)', field(expression, 6274, '').strip())
        if match and match[1] in choices_by_id:
            equal = choices_by_id[match[1]] == int(match[3])
            if equal != (match[2] == '=='):
                hidden.add(id(refs.get(field(expression, 6275))))
    shaders = 0
    for item, x, y, w, h in panel_items(root, refs, width, height, hidden=hidden):
        if w <= 0 or h <= 0:
            continue
        model = refs.get(field(item, 6220), {})
        cid = item['class_id']
        disabled = field(item, 6310, True) is False
        if disabled:
            canvas.saveLayerAlpha(skia.Rect.MakeXYWH(x, y, w, h), 110)
        if cid == 5517:
            print(f'{slug}: rasterizing original shader', flush=True)
            shader(canvas, slug, model, x, y, w, h, tile_count=tile_count)
            shaders += 1
        elif cid == 1683:
            color = rgb(0xFF1C40) if slug == 'audio-buffer' and field(item, 6520) == 998 else TEXT
            painter.text(field(item, 6219, ''), x, y, w, h, color=color, align=field(item, 6400, 1))
        elif cid == 1687:
            painter.knob(x, y, w, h, model, field(item, 6241, ''))
        elif cid == 1762:
            painter.text(field(model, 6391, ''), x, y, w, h, align=0)
        elif cid == 1717:
            # Approximate the native modulator mapping arrow, not a host capture.
            ink = painter.paint(DIM_TEXT, 1.5)
            canvas.drawLine(x + w * .2, y + h * .5, x + w * .75, y + h * .5, ink)
            canvas.drawLine(x + w * .5, y + h * .2, x + w * .75, y + h * .5, ink)
            canvas.drawLine(x + w * .5, y + h * .8, x + w * .75, y + h * .5, ink)
        elif cid == 1714:
            painter.popup(x, y, w, h, model)
        elif cid == 1712:
            painter.button_group(x, y, w, h, model, field(item, 6255, True))
        elif cid == 1702:
            selected = field(document['body'], 6724, False) if field(item, 6240) == 5 else field(model, 210, False)
            on = bool(selected) != bool(field(item, 6552, False))
            painter.button(x, y, w, h, field(item, 6241) or field(model, 374, ''), on)
        elif cid == 1880:
            painter.button(x, y, w, h, field(item, 6241) or field(model, 374, ''))
        elif cid == 1713:
            painter.number(x, y, w, h, item, model)
        elif cid == 1685:
            painter.slider(x, y, w, h, model, field(item, 6244, False))
        elif cid == 1719:
            painter.image(x, y, w, h, field(item, 6259, ''))
        elif cid == 2001:
            color = rgb(0xD88759) if field(model, 10378) == 2 else DIM_TEXT
            center = (x + w / 2, y + h / 2)
            canvas.drawCircle(*center, min(w, h) * .27, painter.paint(color))
            canvas.drawCircle(*center, min(w, h) * .15, painter.paint(FIELD))
        elif cid == 1723:
            canvas.drawCircle(x + w / 2, y + h / 2, min(w, h) * .3, painter.paint(BUTTON_OFF))
        elif cid == 1724:
            painter.box(x, y, w, h, FIELD, 1, FIELD_LINE)
        elif cid == 1804:
            # Display contents come from runtime expressions; keep the shader beneath visible.
            painter.box(x, y, w, h, skia.ColorSetARGB(0, 0, 0, 0), 1, FIELD_LINE)
        elif cid == 4763:
            # The offline preview shows the stored points and straight connectors.
            curve = refs.get(field(item, 7561), {})
            resource = field(curve, 13810, {})
            points = [entry['Object'] for entry in field(resource, 13827, []) if 'Object' in entry]
            painter.box(x, y, w, h, FIELD, 2, FIELD_LINE)
            ink = rgb(0xEAB16D)
            positions = [
                (x + 4 + (w - 8) * field(point, 13822, 0),
                 y + 4 + (h - 8) * (1 - field(point, 13821, 0)))
                for point in points
            ]
            for start, end in zip(positions, positions[1:]):
                canvas.drawLine(*start, *end, painter.paint(ink, 1.5))
            for px, py in positions:
                canvas.drawCircle(px, py, 2.5, painter.paint(ink))
        if disabled:
            canvas.restore()
    return bytes(surface.makeImageSnapshot().encodeToData()), shaders


PREVIEW_PATH = 'presentation/preview.png'
PREVIEW_LIMIT = 2 * 1024 * 1024
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
PANEL_SCOPE = 'Offline source preview with approximate native controls. It does not establish host acceptance.'
SCREENSHOT_SCOPE = 'Cropped Bitwig screenshot of the captured build and state. It does not establish host acceptance.'
PROJECT_FOLDER = re.compile(r'(devices|modulators|grid-modules)/[a-z0-9-]+')


def project_dir(folder: str | Path) -> Path:
    """Resolve a project folder given relative to the repository or as a path."""
    path = Path(folder)
    path = (path if path.is_absolute() else ROOT / path).resolve()
    relative = path.relative_to(ROOT).as_posix()
    if not PROJECT_FOLDER.fullmatch(relative) or not (path / 'bitwig-project.json').is_file():
        raise ValueError(f'{folder}: expected a source workspace such as grid-modules/sonogram')
    return path


def load_project(directory: Path) -> dict:
    return json.loads((directory / 'bitwig-project.json').read_text(encoding='utf-8'))


def artifact_path(directory: Path, project: dict) -> Path:
    path = (directory / project['output']['path']).resolve()
    if directory not in path.parents:
        raise ValueError(f'{directory.name}: output.path must stay inside the project')
    return path


def codec() -> Path:
    for name in ('bwmodule-parser.exe', 'bwmodule-parser'):
        path = ROOT / 'tools/document_codec/target/release' / name
        if path.is_file():
            return path
    raise FileNotFoundError('Document codec is not built; run scripts/build-local-host-tools.py')


def document_from_artifact(artifact: Path) -> bytes:
    """Decode a built device document to JSON with the repository's bounded codec."""
    result = subprocess.run([str(codec()), 'to-json', str(artifact)], capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f'{artifact.name}: codec failed: {result.stderr.decode(errors="replace").strip()}')
    return result.stdout


def write_receipt(target: Path, receipt: dict) -> None:
    (target.parent / 'provenance.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')


def set_preview(directory: Path, kind: str) -> None:
    """Declare the conventional preview in bitwig-project.json, keeping the file's formatting."""
    path = directory / 'bitwig-project.json'
    text = path.read_text(encoding='utf-8')
    project = json.loads(text)
    presentation = project.get('presentation')
    if not isinstance(presentation, dict):
        raise ValueError(f'{directory.name}: add a presentation block with type and description first')
    wanted = {'path': PREVIEW_PATH, 'kind': kind}
    if presentation.get('preview') == wanted:
        return
    presentation['preview'] = wanted
    match = re.search(r'\n(  )"presentation": ', text)
    if not match:
        raise ValueError(f'{directory.name}: presentation must be a top-level key')
    start = match.end()
    decoder = json.JSONDecoder()
    _, end = decoder.raw_decode(text, start)
    block = json.dumps(presentation, indent=2, ensure_ascii=False).replace('\n', '\n  ')
    updated = text[:start] + block + text[end:]
    if json.loads(updated)['presentation'] != presentation:
        raise RuntimeError('presentation update did not round-trip')
    path.write_text(updated, encoding='utf-8')


def render_project(folder: str | Path, platform_project: dict | None = None) -> dict:
    """Render the panel preview of a project from its built artifact.

    A declared screenshot is never replaced. Returns a short status record.
    `platform_project` is the complete contract of another platform; its
    artifact is rendered instead of the main manifest's.
    """
    directory = project_dir(folder)
    project = load_project(directory)
    preview = project.get('presentation', {}).get('preview')
    if preview and preview.get('kind') == 'screenshot':
        return {'project': directory.name, 'status': 'screenshot kept'}
    if preview and preview.get('path') != PREVIEW_PATH:
        raise ValueError(f'{directory.name}: rendered previews use {PREVIEW_PATH}')
    artifact = artifact_path(directory, platform_project or project)
    if not artifact.is_file():
        raise FileNotFoundError(f'{directory.name}: build the project first; {artifact} is missing')
    data = document_from_artifact(artifact)
    document = json.loads(data)
    if document['metadata']['fields']['creator']['value'] not in ('Polarity', 'Robert'):
        raise ValueError('Only original Polarity source documents are supported')
    image, shaders = render(directory.name, document)
    target = directory / PREVIEW_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(image)
    write_receipt(target, {
        'scope': PANEL_SCOPE,
        'kind': 'panel-preview',
        'sourceArtifactSha256': hashlib.sha256(artifact.read_bytes()).hexdigest(),
        'sourceDocumentSha256': hashlib.sha256(data).hexdigest(),
        'pngSha256': hashlib.sha256(image).hexdigest(),
        'shaderCount': shaders,
    })
    set_preview(directory, 'panel-preview')
    return {'project': directory.name, 'status': 'rendered', 'bytes': len(image), 'shaders': shaders}


def set_screenshot(folder: str | Path, image_path: Path, *, capture: str | None = None,
                   crop: list[int] | None = None) -> dict:
    """Store an already cropped Bitwig screenshot as the project's preview."""
    directory = project_dir(folder)
    image = image_path.read_bytes()
    if not image.startswith(PNG_SIGNATURE) or len(image) > PREVIEW_LIMIT:
        raise ValueError('Screenshot must be a PNG of at most 2 MiB')
    target = directory / PREVIEW_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(image)
    receipt = {'scope': SCREENSHOT_SCOPE, 'kind': 'screenshot', 'pngSha256': hashlib.sha256(image).hexdigest()}
    if capture:
        receipt['sourceCapture'] = capture
    if crop:
        receipt['crop'] = crop
    write_receipt(target, receipt)
    set_preview(directory, 'screenshot')
    return {'project': directory.name, 'status': 'screenshot stored', 'bytes': len(image)}


def main():
    parser = argparse.ArgumentParser(
        description='Render offline panel previews from built device artifacts. '
                    'Projects whose preview is a Bitwig screenshot are left unchanged.')
    parser.add_argument('projects', nargs='+', help='project folders such as grid-modules/sonogram')
    args = parser.parse_args()
    for folder in args.projects:
        print(json.dumps(render_project(folder)), flush=True)


if __name__ == '__main__':
    main()
