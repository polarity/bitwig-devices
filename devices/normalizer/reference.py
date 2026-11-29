"""Offline reference model for the Normalizer loudness and clipper DSP."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence


LUFS_FLOOR = -100.0
TARGET_DEFAULT = -14.0
GAIN_MIN = -36.0
GAIN_MAX = 36.0
CEILING_DEFAULT = -0.1
UPDATE_HZ = 10
WINDOW_BLOCKS = 30
WINDOW_SECONDS = 3.0
GAIN_RAMP_SECONDS = 0.010
CLIP_HOLD_SECONDS = 0.500

# Parameters from ITU-R BS.1770-5. These produce the normative 48 kHz
# coefficients and allow a response-equivalent bilinear transform elsewhere.
SHELF_FREQUENCY_HZ = 1681.974450955533
SHELF_GAIN_DB = 3.999843853973347
SHELF_Q = 0.7071752369554196
SHELF_VB_EXPONENT = 0.4996667741545416
RLB_FREQUENCY_HZ = 38.13547087602444
RLB_Q = 0.5003270373238773


@dataclass(frozen=True)
class BiquadCoefficients:
    """Direct-form biquad coefficients with a0 normalized to unity."""

    b0: float
    b1: float
    b2: float
    a1: float
    a2: float


def k_weighting_coefficients(
    sample_rate: float,
) -> tuple[BiquadCoefficients, BiquadCoefficients]:
    """Return BS.1770 K-weighting shelf and RLB coefficients."""
    if sample_rate <= 2.0 * SHELF_FREQUENCY_HZ:
        raise ValueError("sample rate is too low for the K-weighting design")

    shelf_k = math.tan(math.pi * SHELF_FREQUENCY_HZ / sample_rate)
    shelf_vh = 10.0 ** (SHELF_GAIN_DB / 20.0)
    shelf_vb = shelf_vh**SHELF_VB_EXPONENT
    shelf_a0 = 1.0 + shelf_k / SHELF_Q + shelf_k * shelf_k
    shelf = BiquadCoefficients(
        (shelf_vh + shelf_vb * shelf_k / SHELF_Q + shelf_k * shelf_k)
        / shelf_a0,
        2.0 * (shelf_k * shelf_k - shelf_vh) / shelf_a0,
        (shelf_vh - shelf_vb * shelf_k / SHELF_Q + shelf_k * shelf_k)
        / shelf_a0,
        2.0 * (shelf_k * shelf_k - 1.0) / shelf_a0,
        (1.0 - shelf_k / SHELF_Q + shelf_k * shelf_k) / shelf_a0,
    )

    rlb_k = math.tan(math.pi * RLB_FREQUENCY_HZ / sample_rate)
    rlb_a0 = 1.0 + rlb_k / RLB_Q + rlb_k * rlb_k
    rlb = BiquadCoefficients(
        1.0,
        -2.0,
        1.0,
        2.0 * (rlb_k * rlb_k - 1.0) / rlb_a0,
        (1.0 - rlb_k / RLB_Q + rlb_k * rlb_k) / rlb_a0,
    )
    return shelf, rlb


class Biquad:
    """Double-precision transposed-direct-form-II biquad."""

    def __init__(self, coefficients: BiquadCoefficients) -> None:
        self.coefficients = coefficients
        self.s1 = 0.0
        self.s2 = 0.0

    def reset(self) -> None:
        self.s1 = 0.0
        self.s2 = 0.0

    def process(self, value: float) -> float:
        c = self.coefficients
        output = c.b0 * value + self.s1
        self.s1 = c.b1 * value - c.a1 * output + self.s2
        self.s2 = c.b2 * value - c.a2 * output
        return output


class LoudnessController:
    """Ungated 3-second, 10 Hz short-term loudness with resettable max hold."""

    def __init__(self, sample_rate: int, channels: int = 2) -> None:
        if sample_rate % UPDATE_HZ:
            raise ValueError("sample rate must provide exact 100 ms blocks")
        if channels not in (1, 2):
            raise ValueError("Normalizer supports mono or stereo")
        self.sample_rate = sample_rate
        self.channels = channels
        self.block_frames = sample_rate // UPDATE_HZ
        shelf, rlb = k_weighting_coefficients(float(sample_rate))
        self.filters = [
            (Biquad(shelf), Biquad(rlb)) for _ in range(channels)
        ]
        self.reset()

    def reset(self) -> None:
        """Clear filter memory, the 3-second window, readiness, and max hold."""
        for channel_filters in getattr(self, "filters", []):
            for stage in channel_filters:
                stage.reset()
        self.energy_blocks = [0.0] * WINDOW_BLOCKS
        self.write_index = 0
        self.valid_blocks = 0
        self.block_energy = 0.0
        self.block_position = 0
        self.current_lufs = LUFS_FLOOR
        self.held_max_lufs = LUFS_FLOOR

    @property
    def ready(self) -> bool:
        return self.valid_blocks == WINDOW_BLOCKS

    def process_frame(self, frame: Sequence[float]) -> bool:
        """Consume one mono/stereo frame; return true on a 10 Hz update."""
        if len(frame) != self.channels:
            raise ValueError("frame channel count does not match controller")
        energy = 0.0
        for value, (shelf, rlb) in zip(frame, self.filters):
            weighted = rlb.process(shelf.process(float(value)))
            energy += weighted * weighted
        self.block_energy += energy
        self.block_position += 1
        if self.block_position < self.block_frames:
            return False

        self.energy_blocks[self.write_index] = self.block_energy / self.block_frames
        self.write_index = (self.write_index + 1) % WINDOW_BLOCKS
        self.valid_blocks = min(WINDOW_BLOCKS, self.valid_blocks + 1)
        self.block_energy = 0.0
        self.block_position = 0

        if self.ready:
            mean_energy = sum(self.energy_blocks) / WINDOW_BLOCKS
            if mean_energy > 0.0:
                self.current_lufs = -0.691 + 10.0 * math.log10(mean_energy)
            else:
                self.current_lufs = LUFS_FLOOR
            self.current_lufs = max(LUFS_FLOOR, self.current_lufs)
            self.held_max_lufs = max(self.held_max_lufs, self.current_lufs)
        return True

    def process(self, frames: Iterable[Sequence[float]]) -> int:
        """Consume frames and return the number of completed 100 ms updates."""
        return sum(self.process_frame(frame) for frame in frames)


def normalize_gain(
    target_lufs: float,
    held_max_lufs: float,
    manual_gain_db: float,
    *,
    ready: bool,
) -> tuple[float, bool]:
    """Return one-shot persistent auto gain and whether its limit was hit."""
    if not ready:
        raise ValueError("Normalize requires a complete 3-second window")
    requested = target_lufs - held_max_lufs - manual_gain_db
    applied = min(GAIN_MAX, max(GAIN_MIN, requested))
    return applied, applied != requested


def db_to_amplitude(db: float) -> float:
    """Convert decibels to a linear amplitude factor."""
    return 10.0 ** (db / 20.0)


def pcm_hard_clip(value: float, ceiling_dbfs: float, enabled: bool = True) -> float:
    """Clamp one PCM sample without look-ahead, oversampling, or state."""
    if not enabled:
        return value
    ceiling = db_to_amplitude(ceiling_dbfs)
    return min(ceiling, max(-ceiling, value))


class GainClipper:
    """Reference gain ramp, sample clamp, output peak, and clip-hold state."""

    def __init__(self, sample_rate: int) -> None:
        self.sample_rate = sample_rate
        self.ramp_frames = max(1, round(GAIN_RAMP_SECONDS * sample_rate))
        self.clip_hold_frames = max(1, round(CLIP_HOLD_SECONDS * sample_rate))
        self.current_gain_db = 0.0
        self.target_gain_db = 0.0
        self.ramp_remaining = 0
        self.clip_hold_remaining = 0
        self.output_peak = 0.0

    @property
    def clip_active(self) -> bool:
        return self.clip_hold_remaining > 0

    def set_gain(self, manual_gain_db: float, auto_gain_db: float) -> None:
        self.target_gain_db = min(
            GAIN_MAX * 2.0,
            max(GAIN_MIN * 2.0, manual_gain_db + auto_gain_db),
        )
        self.ramp_remaining = self.ramp_frames

    def process_frame(
        self,
        frame: Sequence[float],
        *,
        ceiling_dbfs: float = CEILING_DEFAULT,
        clip_enabled: bool = True,
    ) -> tuple[float, ...]:
        if self.ramp_remaining > 0:
            self.current_gain_db += (
                self.target_gain_db - self.current_gain_db
            ) / self.ramp_remaining
            self.ramp_remaining -= 1
        gain = db_to_amplitude(self.current_gain_db)
        ceiling = db_to_amplitude(ceiling_dbfs)
        clipped_now = False
        output: list[float] = []
        for sample in frame:
            driven = float(sample) * gain
            if clip_enabled and abs(driven) > ceiling:
                clipped_now = True
            result = min(ceiling, max(-ceiling, driven)) if clip_enabled else driven
            output.append(result)
        self.output_peak = max((abs(value) for value in output), default=0.0)
        if clipped_now:
            self.clip_hold_remaining = self.clip_hold_frames
        elif self.clip_hold_remaining > 0:
            self.clip_hold_remaining -= 1
        return tuple(output)
