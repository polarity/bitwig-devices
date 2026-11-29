"""Shared layout and control definitions for the native panel and its preview."""
from dataclasses import dataclass


WIDTH, HEIGHT = 118, 53
PARTIALS = 32
DICE = (70, 2, 12, 5)
DICE_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 15 15">
  <path fill="#f1f1f1" d="M7.5 1 14 4.4 7.5 7.8 1 4.4Z"/>
  <path fill="#cecece" d="M1 4.4 7.5 7.8v6.3L1 10.7Z"/>
  <path fill="#a7a7a7" d="M7.5 7.8 14 4.4v6.3l-6.5 3.4Z"/>
  <g fill="#3a3a3a">
    <ellipse cx="7.5" cy="4.4" rx="1.02" ry=".63"/>
    <ellipse cx="2.8" cy="7.4" rx=".7" ry=".85"/>
    <ellipse cx="5.6" cy="10.8" rx=".7" ry=".85"/>
    <ellipse cx="9.15" cy="11.25" rx=".62" ry=".78"/>
    <ellipse cx="10.75" cy="9.25" rx=".62" ry=".78"/>
    <ellipse cx="12.35" cy="7.25" rx=".62" ry=".78"/>
  </g>
</svg>"""
DICE_TOOLTIP = "Randomize the current tab for H02-H32"
FADER_TABS = ("Level", "Decay", "Attack")
SPECTRUM = (5, 12, 108, 9)
SPECTRUM_OCTAVES = 10
SONOGRAM_TILES = 6
SPECTRUM_TICKS = ((0, "1x / 20"), (2, "4x / 80"), (4, "16x / 320"),
                  (6, "64x / 1.28k"), (8, "256x / 5.12k"), (10, "1024x / 20k"))
FADER_Y, FADER_HEIGHT = 25, 8
SCALE_Y = FADER_Y + FADER_HEIGHT
KNOB_Y, KNOB_WIDTH, KNOB_HEIGHT = 41, 12, 8
LABEL_Y = KNOB_Y + KNOB_HEIGHT

SPECTRUM_LEGEND = (
    ("spectrum-title", "PARTIAL RATIO / OUTPUT Hz", 5, 45, 8),
    ("legend-editable", "H01-32", 71, 14, 1),
    ("legend-generated", "H33-64", 94, 14, 11),
)


@dataclass(frozen=True)
class Control:
    name: str
    identifier: str
    default: float
    minimum: float = 0.0
    maximum: float = 1.0
    unit: int = 1
    tooltip: str = ""
    domain: int = 0
    origin: int = 0


GLOBALS = (
    Control("Attack", "ATTACK", 0.30, tooltip="Voice attack: 0.5 ms to 2 s"),
    Control("Decay", "DECAY", 0.50, tooltip="Time from the attack peak to Sustain: 5 ms to 10 s"),
    Control("Sustain", "SUSTAIN", 0.80, tooltip="Voice level while held after Decay"),
    Control("Release", "RELEASE", 0.40, tooltip="Time to silence after note-off: 5 ms to 10 s"),
    Control("Spread", "SPREAD", 0.0, -3.0, 3.0, 0,
            "Compress or expand the spacing above the fundamental", origin=2),
    Control("Bend", "BEND", 0.0, -1.0, 1.0, 0,
            "Curve the spacing toward the high partials", origin=2),
    Control("Roll-off", "ROLLOFF", 0.0,
            tooltip="Attenuates upper partials evenly in dB across the knob range. The fundamental stays at its set level."),
    Control("High Partials", "TAIL", 0.0,
            tooltip="Adds H33-64 above the 32 faders. Higher partials get progressively quieter."),
    Control("Output", "OUTPUT", -6.0, -36.0, 6.0, 2, "Output trim in dB", domain=1, origin=3),
)


def control_label(spec: Control) -> str:
    return "H33-64" if spec.identifier == "TAIL" else spec.name.upper()


def spectrum_tick_x(octave: int) -> int:
    center = SPECTRUM[0] + SPECTRUM[2] * octave // SPECTRUM_OCTAVES
    return min(max(center - 7, SPECTRUM[0]), SPECTRUM[0] + SPECTRUM[2] - 14)


def partial_control(index: int, tab: str) -> Control:
    name = f"H{index:02}"
    if tab != "Level":
        tooltip = f"{name} {tab.lower()} time: 1/16x to 1x global {tab}"
        if tab == "Attack":
            tooltip += ". Play a new note to hear the onset."
        return Control(f"{name} {tab}", f"{tab[0]}{index:02}", 1.0,
                       tooltip=tooltip)
    label = "Fundamental" if index == 1 else f"Partial {index}"
    return Control(name, name, float(index == 1), tooltip=f"{label} level")


def partial_x(index: int) -> int:
    return 4 + 3 * (index - 1) + 4 * ((index - 1) // 8)


def global_x(index: int) -> int:
    return 3 + index * KNOB_WIDTH + (2 if index >= 4 else 0)
