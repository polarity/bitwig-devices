"""Original Rivet panel geometry, shared by native widgets and SkSL rails.

Coordinates are Bitwig grid units (four design pixels). Small native knobs
need at least eight columns: narrower allocations left-align their visual
instead of centering it with the label.
"""
from dataclasses import dataclass


WIDTH, HEIGHT = 197, 53


@dataclass(frozen=True)
class Section:
    name: str
    title: str
    left: int
    right: int


SECTIONS = (
    Section("global", "RIVET", 4, 29),
    Section("osc1", "OSC 1", 29, 49),
    Section("osc2", "OSC 2", 49, 69),
    Section("osc3", "OSC 3", 69, 89),
    Section("mod", "MODULATION", 89, 113),
    Section("mixer", "MIX / DRIVE", 113, 138),
    Section("filter", "FILTER LP4", 138, 165),
    Section("contours", "FILTER ENV", 165, 193),
)


@dataclass(frozen=True)
class Item:
    section: str
    kind: str
    text: str
    x: int
    y: int
    width: int
    height: int
    control: str = ""


def panel_items() -> list[Item]:
    items = [Item(s.name, "label", s.title, s.left + 2, 3,
                  s.right - s.left - 4, 3) for s in SECTIONS]

    def labeled(section, kind, name, text, x, label_y, y, width, height=9):
        items.append(Item(section, "label", text, x, label_y, width, 3, name))
        items.append(Item(section, kind, "", x, y, width, height, name))

    def switch(section, name, text, x, y, width):
        items.append(Item(section, "toggle", text, x, y, width, 4, name))

    labeled("global", "popup", "Octave", "OCT", 6, 9, 13, 10, 5)
    labeled("global", "knob", "Fine", "FINE", 17, 9, 13, 10)
    labeled("global", "knob", "Glide", "GLIDE", 6, 23, 27, 10)
    labeled("global", "knob", "Drift", "DRIFT", 17, 23, 27, 10)
    items.append(Item("global", "label", "LEG", 6, 37, 10, 3, "Legato"))
    switch("global", "Legato", "", 6, 43, 10)
    labeled("global", "knob", "Master", "MASTER", 17, 37, 41, 10)

    for n, x in ((1, 31), (2, 51), (3, 71)):
        section, prefix = f"osc{n}", f"Oscillator {n}"
        switch(section, prefix + " On", "ON", x, 9, 16)
        labeled(section, "popup", prefix + " Range", "RANGE", x, 16, 20, 16, 5)
        labeled(section, "popup", prefix + " Wave", "WAVE", x, 27, 31, 16, 5)
        if n == 1:
            labeled(section, "knob", prefix + " Level", "LEVEL", x + 4, 38, 42, 8)
        else:
            labeled(section, "knob", prefix + " Level", "LEVEL", x, 38, 42, 8)
            labeled(section, "knob", prefix + " Detune", "TUNE", x + 9, 38, 42, 8)

    # Modulation bus: amount and source mix, two destinations, LFO mode.
    labeled("mod", "knob", "Mod Amount", "AMOUNT", 91, 9, 13, 10)
    labeled("mod", "knob", "Mod Mix", "SOURCE", 102, 9, 13, 10)
    for x, name, title in ((91, "Pitch Mod", "PITCH"), (102, "Filter Mod", "FILTER")):
        items.append(Item("mod", "label", title, x, 25, 10, 3, name))
        switch("mod", name, "", x, 29, 10)
    items.append(Item("mod", "label", "OSC 3 LFO", 91, 38, 21, 3, "LFO Mode"))
    switch("mod", "LFO Mode", "", 91, 42, 10)

    labeled("mixer", "knob", "Noise Level", "NOISE", 115, 9, 13, 10)
    items.append(Item("mixer", "popup", "", 115, 24, 21, 5, "Noise Type"))
    labeled("mixer", "knob", "Load", "LOAD", 126, 9, 13, 10)
    labeled("mixer", "knob", "Feedback", "FDBK", 115, 33, 37, 10)
    labeled("mixer", "popup", "Feedback Type", "TYPE", 126, 33, 37, 10, 5)

    labeled("filter", "knob", "Cutoff", "CUTOFF", 140, 9, 13, 11)
    labeled("filter", "knob", "Resonance", "RES", 152, 9, 13, 11)
    items.append(Item("filter", "label", "TRACK", 140, 25, 11, 3, "Keytrack"))
    items.append(Item("filter", "popup", "", 152, 24, 11, 5, "Keytrack"))
    labeled("filter", "knob", "Contour", "ENV", 140, 33, 37, 11)
    labeled("filter", "popup", "Filter Polarity", "POL", 152, 33, 37, 11, 5)

    items.append(Item("contours", "label", "AMP ENV", 167, 28, 24, 3))
    for prefix, label_y, knob_y, release_y in (("Filter", 9, 13, 23), ("Amp", 33, 37, 47)):
        for x, name, title in ((167, "Attack", "A"), (175, "Decay", "D"), (183, "Sustain", "S")):
            labeled("contours", "knob", f"{prefix} {name}", title, x, label_y, knob_y, 8)
        items.append(Item("contours", "label", "RELEASE", 167, release_y, 12, 3, f"{prefix} Release"))
        switch("contours", f"{prefix} Release", "", 179, release_y, 12)
    validate(items)
    return items


def validate(items: list[Item]) -> None:
    sections = {s.name: s for s in SECTIONS}
    for item in items:
        section = sections[item.section]
        assert section.left < item.x < item.x + item.width < section.right, item
        assert 2 <= item.y < item.y + item.height <= 51, item
        if item.kind == "knob":
            assert item.width >= 8 and item.height >= 8, item
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            assert not (a.x < b.x + b.width and b.x < a.x + a.width
                        and a.y < b.y + b.height and b.y < a.y + a.height), (a, b)


def shader_geometry() -> tuple[str, str]:
    """Generate section boundaries from the exact native control coordinate map."""
    dividers = " + ".join(f"lineMask(p.x, {s.left * 4}., .42)" for s in SECTIONS[1:])
    rails = " + ".join(
        f"rect(p, float4({item.x * 4}., {(item.y + item.height + 1) * 4}., {item.width * 4}., 1.5))"
        for item in panel_items() if item.kind == "label" and not item.control
    )
    return dividers, rails
