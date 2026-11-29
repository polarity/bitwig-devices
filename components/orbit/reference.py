"""Small scalar invariants shared by Orbit tests and measurement tooling.

This is not a second production DSP implementation. The authoritative port is
``orbit_v1.nitro``; these functions make its sample-rate and trigger contracts
easy to test without a Bitwig host.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


def note_to_hz(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69.0) / 12.0)


def control_interval(sample_rate: int) -> int:
    return max(1, int(sample_rate / 2000.0))


def max_delay(sample_rate: int) -> int:
    return 63 * sample_rate // 1000 + 16


def string_delay(note: float, sample_rate: int) -> float:
    return max(4.0, min(float(max_delay(sample_rate) - 4), sample_rate / note_to_hz(note)))


def string_rt60(damping: float) -> float:
    value = max(0.0, min(1.0, damping))
    return 0.07 * 2.0 ** (value * (2.0 - value) * 8.0)


def loop_feedback(note: float, sample_rate: int, damping: float) -> float:
    delay = string_delay(note, sample_rate)
    feedback = math.exp(math.log(0.001) * delay / max(1.0, string_rt60(damping) * sample_rate))
    if damping >= 0.95:
        feedback += 20.0 * (damping - 0.95) * (1.0 - feedback)
    return feedback


def modal_resolution(voices: int) -> int:
    if voices not in (1, 2, 4):
        raise ValueError("Orbit supports 1, 2 or 4 voices")
    return 64 // voices - 4


@dataclass
class TriggerRouter:
    """Reference for the non-persistent counter and voice rotation contract."""

    voices: int = 1
    counter: int = 1
    active_voice: int = 0

    def observe(self, value: int) -> bool:
        if value == self.counter:
            return False
        self.counter = value
        self.active_voice = (self.active_voice + 1) % self.voices
        return True
