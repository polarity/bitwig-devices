"""Small scalar oracle for the FILAR synthesis and control laws."""
import math


def ratio(harmonic: int, spread: float = 0.0, bend: float = 0.0) -> float:
    return 1.0 + 2.0**spread * (harmonic - 1)**(1.0 + 0.15 * bend)


def rolloff_weight(harmonic: int) -> int:
    return 0 if harmonic == 1 else 2 * (3 * harmonic + 1)


def rolloff_gain(harmonic: int, rolloff: float) -> float:
    return (1.0 + rolloff_weight(harmonic)) ** -max(0.0, min(1.0, rolloff))


def tail_level(harmonic: int, tail: float) -> float:
    return tail * 0.12 * (32 / harmonic)**2


def nyquist_gain(frequency: float, sample_rate: float) -> float:
    x = max(0.0, min(1.0, (0.49 - frequency / sample_rate) * 25.0))
    return x * x * (3.0 - 2.0 * x)


def partial_duration(global_seconds: float, setting: float) -> float:
    return global_seconds * 16**(max(0.0, min(1.0, setting)) - 1.0)


def held_envelope(age: float, attack: float, decay: float, sustain: float) -> float:
    if age <= attack:
        return max(0.0, age / attack)
    return 1.0 + (sustain - 1.0) * min(1.0, (age - attack) / decay)


def sine(phase: float) -> float:
    phase %= 1.0
    if phase > 0.5:
        phase -= 1.0
    if phase > 0.25:
        phase = 0.5 - phase
    if phase < -0.25:
        phase = -0.5 - phase
    angle = math.tau * phase
    square = angle * angle
    return angle * (1.0 + square * (-1 / 6 + square * (1 / 120 + square * (-1 / 5040 + square / 362880))))
