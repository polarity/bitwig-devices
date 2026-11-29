"""Independent musical reference for tonic-centered, C-relative pitch output."""
from __future__ import annotations

import math

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SCALES = (
    ("Project", ()),
    ("Chromatic", tuple(range(12))),
    ("Major", (0, 2, 4, 5, 7, 9, 11)),
    ("Dorian", (0, 2, 3, 5, 7, 9, 10)),
    ("Phrygian", (0, 1, 3, 5, 7, 8, 10)),
    ("Lydian", (0, 2, 4, 6, 7, 9, 11)),
    ("Mixolydian", (0, 2, 4, 5, 7, 9, 10)),
    ("Minor", (0, 2, 3, 5, 7, 8, 10)),
    ("Locrian", (0, 1, 3, 5, 6, 8, 10)),
    ("Harmonic Minor", (0, 2, 3, 5, 7, 8, 11)),
    ("Melodic Minor", (0, 2, 3, 5, 7, 9, 11)),
    ("Major Pentatonic", (0, 2, 4, 7, 9)),
    ("Minor Pentatonic", (0, 3, 5, 7, 10)),
    ("Minor Blues", (0, 3, 5, 6, 7, 10)),
    ("Custom", ()),
)
CUSTOM = len(SCALES) - 1
MAJOR_MASK = sum(1 << pitch for pitch in SCALES[2][1])


def pitch_classes(scale: int = 0, root: int = 0, custom_mask: int = MAJOR_MASK,
                  project_notes: tuple[int, ...] = tuple(range(12))) -> set[int]:
    if scale == 0:
        notes = {note % 12 for note in project_notes}
    elif scale == CUSTOM:
        notes = {(root + step) % 12 for step in range(12) if custom_mask & (1 << step)}
    else:
        notes = {(root + step) % 12 for step in SCALES[scale][1]}
    return notes or set(range(12))


def quantize(value: float, scale: int = 0, root: int = 0, custom_mask: int = MAJOR_MASK,
             project_notes: tuple[int, ...] = tuple(range(12)), project_root: int = 0) -> float:
    # Non-finite modulation must not produce an invalid index or poison output.
    if not math.isfinite(value):
        value = 0.0
    center = (project_root if scale == 0 else root) % 12
    pitch = center + 60.0 * max(-1.0, min(1.0, value))
    notes = pitch_classes(scale, root, custom_mask, project_notes)
    candidates = (note for note in range(center - 60, center + 61) if note % 12 in notes)
    return min(candidates, key=lambda note: (abs(pitch - note), note)) / 60.0
