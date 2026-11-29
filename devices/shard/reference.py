"""Small numerical reference model for SHARD's spectral band mapping."""
from __future__ import annotations

import math


SPLITS = (3, 7, 15, 31, 63)
LOW_HZ = 20.0
HIGH_HZ = 20_000.0


def band_index(frequency_hz: float, split: int, sample_rate: float) -> int:
    if split not in SPLITS:
        split = 15
    maximum_hz = min(HIGH_HZ, sample_rate * 0.5)
    if frequency_hz <= LOW_HZ:
        position = 0.0
    else:
        position = math.log(min(frequency_hz, maximum_hz) / LOW_HZ) / math.log(maximum_hz / LOW_HZ)
    return min(split - 1, max(0, int(position * split)))


def band_edges(split: int, sample_rate: float) -> list[float]:
    maximum_hz = min(HIGH_HZ, sample_rate * 0.5)
    ratio = maximum_hz / LOW_HZ
    return [LOW_HZ * ratio ** (index / split) for index in range(split + 1)]


def gain_from_db(gain_db: float) -> float:
    return 0.0 if gain_db <= -59.999 else 10.0 ** (gain_db * 0.05)


def spectral_mix(gain_db: float, wet: float) -> float:
    amount = min(1.0, max(0.0, wet))
    return (1.0 - amount) + amount * gain_from_db(gain_db)
