"""Small executable reference formulas for the Halftime device contract."""

from __future__ import annotations

import math


MAX_BUFFER_SECONDS = 24.0


def semitones_to_rate(semitones: float) -> float:
    """Convert a pitch offset to tape-style playback speed."""
    clamped = max(-24.0, min(24.0, semitones))
    quantized = math.floor(clamped + 0.5)
    return 2.0 ** (quantized / 12.0)


def required_frames(
    bars: int,
    bar_length_beats: float,
    beats_per_frame: float,
) -> int:
    """Return the nearest sample count for a host-synchronized capture."""
    if not 1 <= bars <= 5:
        raise ValueError("bars must be between 1 and 5")
    if bar_length_beats <= 0.0 or beats_per_frame <= 0.0:
        raise ValueError("transport values must be positive")
    return int((bars * bar_length_beats) / beats_per_frame + 0.5)


def maximum_frames(sample_rate: int) -> int:
    """Return the per-bank 24-second capacity."""
    if sample_rate <= 0:
        raise ValueError("sample rate must be positive")
    return int(sample_rate * MAX_BUFFER_SECONDS)


def wrap_index(index: int, length: int) -> int:
    """Wrap an index into one captured segment."""
    if length <= 0:
        raise ValueError("length must be positive")
    return index % length


def hermite4(y_minus_1: float, y0: float, y1: float, y2: float, phase: float) -> float:
    """Interpolate four samples with a cubic Hermite polynomial."""
    if not 0.0 <= phase <= 1.0:
        raise ValueError("phase must be normalized")
    c0 = y0
    c1 = 0.5 * (y1 - y_minus_1)
    c2 = y_minus_1 - 2.5 * y0 + 2.0 * y1 - 0.5 * y2
    c3 = 0.5 * (y2 - y_minus_1) + 1.5 * (y0 - y1)
    return ((c3 * phase + c2) * phase + c1) * phase + c0


def equal_power_gains(mix_percent: float) -> tuple[float, float]:
    """Return dry and wet gains for the public Mix control."""
    normalized = max(0.0, min(100.0, mix_percent)) * 0.01
    if normalized <= 0.0:
        return 1.0, 0.0
    if normalized >= 1.0:
        return 0.0, 1.0
    angle = normalized * math.pi * 0.5
    return math.cos(angle), math.sin(angle)
