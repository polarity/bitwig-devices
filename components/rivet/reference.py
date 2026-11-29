"""Scalar reference model for the original Rivet mono synthesizer.

This module is intentionally independent from Bitwig's runtime.  It is the
executable specification used to test calibration, state transitions and
numerical safety before the same structure is expressed in Nitro.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Iterable


TAU = 2.0 * math.pi
MIX_EXPONENT = 1.108766
MIX_BLEED = 10.0 ** (-47.701 / 20.0)
THERMAL_VOLTAGE = 0.026

# Original Rivet defaults for measurements not yet present in DSP_SPEC.md.
# Rows are oscillators, columns are Triangle, Tri/Saw, Saw, Square, Pulse,
# Narrow Pulse.  Values are intentionally small and deterministic.
GAIN_CALIBRATION = (
    (0.982, 0.995, 1.000, 0.992, 0.987, 0.976),
    (0.989, 1.004, 1.008, 0.997, 0.991, 0.981),
    (0.976, 0.990, 0.996, 0.986, 0.982, 0.972),
)
PITCH_CENTS = (
    (-1.8, -1.1, -0.7, -0.4, 0.1, 0.7),
    (1.2, 0.8, 0.5, 0.2, -0.4, -0.9),
    (-2.5, -1.7, -1.0, -0.2, 0.5, 1.1),
)


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def fast_tanh(value: float) -> float:
    """Nitro-compatible rational tanh approximation used by both models."""
    x = clamp(value, -3.0, 3.0)
    x2 = x * x
    return x * (27.0 + x2) / (27.0 + 9.0 * x2)


def fast_tanh_derivative(value: float) -> float:
    if value <= -3.0 or value >= 3.0:
        return 0.0
    x2 = value * value
    denominator = 27.0 + 9.0 * x2
    return (729.0 - 162.0 * x2 + 9.0 * x2 * x2) / (denominator * denominator)


def transistor_saturation(value: float) -> float:
    scale = 2.0 * THERMAL_VOLTAGE
    return scale * fast_tanh(value / scale)


def transistor_saturation_derivative(value: float) -> float:
    return fast_tanh_derivative(value / (2.0 * THERMAL_VOLTAGE))


def poly_blep(phase: float, increment: float) -> float:
    if phase < increment:
        t = phase / max(increment, 1.0e-12)
        return t + t - t * t - 1.0
    if phase > 1.0 - increment:
        t = (phase - 1.0) / max(increment, 1.0e-12)
        return t * t + t + t + 1.0
    return 0.0


def white_from(state: int) -> float:
    """Uniform white noise in [-1, 1) from a wrapped 32-bit LCG state."""
    signed = state - 0x100000000 if state & 0x80000000 else state
    value = signed * 0.0000000004656612873
    value -= math.floor(value)
    return value * 2.0 - 1.0


def lcg(state: int) -> int:
    return (1664525 * state + 1013904223) & 0xFFFFFFFF


class DeterministicDrift:
    """Slow seeded pitch drift, normalised so full depth is 0.05 semitones RMS."""

    CORNER_HZ = 0.37
    FULL_DEPTH_SEMITONES = 0.05

    def __init__(self, sample_rate: float, seed: int = 0x44525446) -> None:
        self.sample_rate = sample_rate
        self.state = seed & 0xFFFFFFFF
        self.filtered = 0.0
        self.coefficient = 1.0 - math.exp(-TAU * self.CORNER_HZ / sample_rate)
        # A one-pole fed with uniform noise (variance 1/3) has variance
        # k / (3 * (2 - k)); undo it so the drift control sets real depth.
        self.gain = math.sqrt(3.0 * (2.0 - self.coefficient) / self.coefficient)

    def next(self, amount: float) -> float:
        """Return drift in semitones for an amount in percent (0..100)."""
        self.state = lcg(self.state)
        self.filtered += self.coefficient * (white_from(self.state) - self.filtered)
        return self.filtered * self.gain * clamp(amount * 0.01, 0.0, 1.0) * self.FULL_DEPTH_SEMITONES


def pulse_width(waveform: int) -> float:
    return 0.25 if waveform == 4 else (0.125 if waveform >= 5 else 0.5)


def oscillator_wave(oscillator: int, waveform: int, phase: float, increment: float) -> float:
    """Triangle, tri/saw, saw and three DC-free pulses for one phase value."""
    triangle = 4.0 * abs(phase - 0.5) - 1.0
    if waveform <= 0:
        return triangle
    saw = 2.0 * phase - 1.0 - poly_blep(phase, increment)
    if waveform == 1:
        return 0.58 * triangle + 0.42 * saw
    if waveform == 2:
        return 0.18 * triangle - 0.82 * saw if oscillator == 2 else saw
    width = pulse_width(waveform)
    square = 1.0 if phase < width else -1.0
    edge = phase - width
    if edge < 0.0:
        edge += 1.0
    square += poly_blep(phase, increment) - poly_blep(edge, increment)
    # The mixer input is AC coupled: remove the analytic mean.
    return square - (2.0 * width - 1.0)


class PolyBlepOscillator:
    """Free-running oscillator with six compact, band-limited wave shapes."""

    def __init__(self, sample_rate: float, oscillator: int, phase: float = 0.0) -> None:
        self.sample_rate = sample_rate
        self.oscillator = oscillator
        self.phase = phase % 1.0

    def process(self, frequency: float, waveform: int) -> float:
        shape = int(clamp(float(waveform), 0.0, 5.0))
        cents = PITCH_CENTS[self.oscillator][shape]
        calibrated = frequency * 2.0 ** (cents / 1200.0)
        increment = clamp(calibrated / self.sample_rate, 1.0e-8, 0.45)
        value = oscillator_wave(self.oscillator, shape, self.phase, increment)
        self.phase = (self.phase + increment) % 1.0
        return value * GAIN_CALIBRATION[self.oscillator][shape]


class ADSContour:
    """State-continuous ADS envelope; enabled release reuses decay time.

    The attack charges toward ATTACK_TARGET and is cut at 1.0, so the attack
    control is the time from zero to the peak. A disabled release discharges
    with FAST_RELEASE_SECONDS instead of stepping to zero.
    """

    ATTACK_TARGET = 1.25
    ATTACK_SCALE = math.log(ATTACK_TARGET / (ATTACK_TARGET - 1.0))
    FAST_RELEASE_SECONDS = 0.004

    def __init__(self, sample_rate: float) -> None:
        self.sample_rate = sample_rate
        self.level = 0.0
        self.attacking = False

    def _coefficient(self, seconds: float, scale: float = 1.0) -> float:
        return 1.0 - math.exp(-scale / (max(seconds, 1.0e-4) * self.sample_rate))

    def process(
        self,
        gate: bool,
        trigger: bool,
        attack_seconds: float,
        decay_seconds: float,
        sustain: float,
        release_enabled: bool,
    ) -> float:
        if gate:
            if trigger:
                # Retrigger deliberately keeps the current level.
                self.attacking = True
            if self.attacking:
                self.level += self._coefficient(attack_seconds, self.ATTACK_SCALE) * (
                    self.ATTACK_TARGET - self.level)
                if self.level >= 1.0:
                    self.level = 1.0
                    self.attacking = False
            else:
                self.level += self._coefficient(decay_seconds) * (
                    clamp(sustain, 0.0, 1.0) - self.level)
        else:
            self.attacking = False
            seconds = decay_seconds if release_enabled else self.FAST_RELEASE_SECONDS
            self.level -= self._coefficient(seconds) * self.level
            if self.level < 1.0e-5:
                self.level = 0.0
        return self.level


class PinkNoise:
    """Three weighted one-poles plus white: about -3 dB/octave from 20 Hz up."""

    CORNERS = (16.5, 265.0, 3900.0)
    WEIGHTS = (42.1, 8.01, 2.448)

    def __init__(self, sample_rate: float) -> None:
        self.coefficients = tuple(TAU * corner / sample_rate for corner in self.CORNERS)
        self.states = [0.0, 0.0, 0.0]

    def process(self, white: float) -> float:
        total = 0.1848 * white
        for index, coefficient in enumerate(self.coefficients):
            self.states[index] += coefficient * (white - self.states[index])
            total += self.WEIGHTS[index] * self.states[index]
        return 0.5 * total


class Decimator:
    """Eighth-order elliptic low-pass at 0.45 x host rate, then pick one sample.

    Rows are (b0, b1, a1, a2) with b2 == b0; sections after the first use
    b0 == 1. Designed with scipy.signal.ellip(8, 0.05, 70, 0.9 / factor).
    """

    SECTIONS = {
        4: ((0.0016008635, 0.0019613202, -1.4044577174, 0.5154433609),
            (1.0, -0.5342733668, -1.4070165157, 0.6567853376),
            (1.0, -1.0723014214, -1.4189004118, 0.8199740565),
            (1.0, -1.2243734632, -1.4530177289, 0.9456121310)),
        2: ((0.0132091328, 0.0241514611, -0.8075471912, 0.2207519387),
            (1.0, 1.0243434634, -0.5758495473, 0.4695440096),
            (1.0, 0.4723317683, -0.3501329196, 0.7320645324),
            (1.0, 0.2527137569, -0.2411566067, 0.9199357183)),
    }

    def __init__(self, factor: int) -> None:
        self.sections = self.SECTIONS.get(factor, ())
        self.states = [[0.0, 0.0] for _ in self.sections]

    def process(self, value: float) -> float:
        for (b0, b1, a1, a2), state in zip(self.sections, self.states):
            output = b0 * value + state[0]
            state[0] = b1 * value - a1 * output + state[1]
            state[1] = b0 * value - a2 * output
            value = output
        return value


def oversampling_factor(sample_rate: float) -> int:
    if sample_rate >= 176400.0:
        return 1
    return 2 if sample_rate >= 88200.0 else 4


class ZDFLadder:
    """Five-variable nonlinear ladder solved with a warm-started Newton step."""

    # cutoff_hz describes the -3 dB point of the complete four-pole output.
    # A TPT one-pole uses tan(pi*f/fs); four identical stages reach -3 dB when
    # tan(pi*f/fs) / g == sqrt(2**0.25 - 1).
    LP4_CUTOFF_G_COMPENSATION = 2.2989592227534716
    MAX_TPT_G = 6.313751514675041

    def __init__(self, sample_rate: float) -> None:
        self.sample_rate = sample_rate
        self.stage_state = [0.0, 0.0, 0.0, 0.0]
        self.solution = [0.0, 0.0, 0.0, 0.0, 0.0]
        self.last_stable = self.solution.copy()
        self.taps = (0.0, 0.0, 0.0, 0.0)

    def process(self, input_value: float, cutoff_hz: float, resonance: float) -> float:
        cutoff = clamp(cutoff_hz, 8.0, 0.45 * self.sample_rate)
        g = min(
            self.MAX_TPT_G,
            math.tan(math.pi * cutoff / self.sample_rate)
            * self.LP4_CUTOFF_G_COMPENSATION,
        )
        feedback = 4.15 * clamp(resonance, 0.0, 1.0)
        d, y1, y2, y3, y4 = self.solution
        states = self.stage_state

        for _ in range(4):
            differential_input = input_value - feedback * y4
            sd = transistor_saturation(differential_input)
            s1, s2, s3, s4 = map(transistor_saturation, (y1, y2, y3, y4))
            qd = transistor_saturation_derivative(differential_input)
            q1, q2, q3, q4 = map(
                transistor_saturation_derivative, (y1, y2, y3, y4)
            )
            residual = (
                d - sd,
                y1 - states[0] - g * (d - s1),
                y2 - states[1] - g * (s1 - s2),
                y3 - states[2] - g * (s2 - s3),
                y4 - states[3] - g * (s3 - s4),
            )

            # Solve the cyclic lower-bidiagonal Jacobian analytically.
            a = feedback * qd
            diagonal = (1.0 + g * q1, 1.0 + g * q2, 1.0 + g * q3, 1.0 + g * q4)
            lower = (-g, -g * q1, -g * q2, -g * q3)
            constants = [0.0] * 4
            slopes = [0.0] * 4
            constants[0] = -residual[1] / diagonal[0]
            slopes[0] = -lower[0] / diagonal[0]
            for index in range(1, 4):
                constants[index] = (-residual[index + 1] - lower[index] * constants[index - 1]) / diagonal[index]
                slopes[index] = (-lower[index] * slopes[index - 1]) / diagonal[index]
            delta_d = (-residual[0] - a * constants[3]) / max(1.0e-9, 1.0 + a * slopes[3])
            deltas = [delta_d]
            for index in range(4):
                deltas.append(constants[index] + slopes[index] * delta_d)
            d, y1, y2, y3, y4 = [
                value + clamp(delta, -0.2, 0.2)
                for value, delta in zip((d, y1, y2, y3, y4), deltas)
            ]

        candidate = [d, y1, y2, y3, y4]
        if not all(math.isfinite(value) and abs(value) < 4.0 for value in candidate):
            candidate = self.last_stable.copy()
        else:
            self.last_stable = candidate.copy()
        self.solution = candidate
        self.stage_state = [2.0 * value - state for value, state in zip(candidate[1:], states)]
        self.taps = tuple(candidate[1:])
        return candidate[4]


class MonoNoteStack:
    """Test-side last-note priority model matching the host contract."""

    def __init__(self) -> None:
        self.notes: list[tuple[int, float]] = []
        self.pitch_bend = 0.0
        self.trigger_serial = 0

    def note_on(self, note: int, velocity: float = 1.0) -> None:
        self.notes.append((note, velocity))
        self.trigger_serial += 1

    def note_off(self, note: int) -> None:
        for index in range(len(self.notes) - 1, -1, -1):
            if self.notes[index][0] == note:
                del self.notes[index]
                break

    @property
    def gate(self) -> bool:
        return bool(self.notes)

    @property
    def pitch(self) -> float:
        return (self.notes[-1][0] if self.notes else 60) + self.pitch_bend


@dataclass
class RivetParameters:
    octave: float = 0.0
    fine: float = 0.0
    glide: float = 1.3
    legato: bool = True
    drift: float = 18.0
    master: float = 7.2
    oscillator_on: tuple[bool, bool, bool] = (True, True, False)
    oscillator_range: tuple[int, int, int] = (3, 3, 3)
    oscillator_wave: tuple[int, int, int] = (2, 3, 2)
    oscillator_level: tuple[float, float, float] = (7.0, 5.7, 0.0)
    oscillator_detune: tuple[float, float, float] = (0.0, -0.08, 0.0)
    noise_type: int = 0
    noise_level: float = 0.0
    load: float = 48.0
    feedback: float = 0.0
    feedback_type: int = 0
    cutoff: float = 8.4
    resonance: float = 1.2
    contour: float = 2.0
    filter_polarity: int = 0
    keytrack: int = 2
    filter_attack: float = 2.7
    filter_decay: float = 5.64
    filter_sustain: float = 0.0
    filter_release: bool = True
    amp_attack: float = 1.95
    amp_decay: float = 5.86
    amp_sustain: float = 0.78
    amp_release: bool = True
    mod_amount: float = 0.0
    mod_mix: float = 0.0
    pitch_mod: bool = True
    filter_mod: bool = False
    lfo_mode: bool = False


class RivetVoice:
    """Scalar end-to-end Rivet signal path for offline acceptance tests.

    The structure follows rivet_v1.nitro statement by statement, except that
    controls are not smoothed here. One call renders one host-rate sample.
    """

    RANGE_SEMITONES = (-48.0, -24.0, -12.0, 0.0, 12.0, 24.0)
    KEYTRACK = (0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0)
    LFO_KEY = 36.0
    LFO_TUNE_SCALE = 4.8
    PITCH_MOD_SEMITONES = 12.0
    FILTER_MOD_SEMITONES = 36.0
    CONTOUR_SEMITONES = 96.0

    def __init__(self, sample_rate: float, seed: int = 0x52495645) -> None:
        self.sample_rate = sample_rate
        self.factor = oversampling_factor(sample_rate)
        self.internal_rate = sample_rate * self.factor
        self.phases = [0.173, 0.346, 0.519]
        self.filter = ZDFLadder(self.internal_rate)
        self.filter_env = ADSContour(sample_rate)
        self.amp_env = ADSContour(sample_rate)
        self.drifts = [DeterministicDrift(sample_rate, seed + 7919 * index) for index in range(3)]
        self.noise_state = (seed ^ 0xA5A5A5A5) & 0xFFFFFFFF
        self.pink = PinkNoise(self.internal_rate)
        self.decimator = Decimator(self.factor)
        self.block_x = 0.0
        self.block_y = 0.0
        self.pitch_state = 60.0
        self.started = False
        self.previous_gate = False
        self.previous_trigger = -1.0
        self.feedback_sample = 0.0
        self.increments = (0.0, 0.0, 0.0)

    @staticmethod
    def contour_seconds(knob: float) -> float:
        """Map a 0..10 dial to 1 ms..10 s, one decade per 2.5 units."""
        return 0.001 * 10000.0 ** (clamp(knob, 0.0, 10.0) / 10.0)

    @staticmethod
    def cutoff_from_knob(value: float) -> float:
        x = clamp(value, 0.0, 10.0)
        points = ((0.0, 20.0), (3.0, 141.0), (4.0, 317.0), (5.0, 677.0),
                  (6.0, 1610.0), (7.0, 2844.0), (8.0, 4759.0), (10.0, 20000.0))
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x <= x1:
                position = (x - x0) / (x1 - x0)
                return math.exp(math.log(y0) + position * math.log(y1 / y0))
        return points[-1][1]

    @staticmethod
    def _mixer_gain(knob: float) -> float:
        normalized = clamp(knob / 10.0, 0.0, 1.0)
        return MIX_BLEED + (1.0 - MIX_BLEED) * normalized ** MIX_EXPONENT

    @staticmethod
    def _load(value: float, amount: float) -> float:
        blend = clamp(amount / 100.0, 0.0, 1.0)
        driven = value * (1.0 + 2.992 * blend)
        curved = fast_tanh(1.35 * driven) / 1.35
        return driven * (1.0 - 0.58 * blend) + curved * 0.58 * blend

    @staticmethod
    def _frequency(semitone: float) -> float:
        return 440.0 * 2.0 ** ((semitone - 69.0) / 12.0)

    def process_sample(
        self,
        pitch: float,
        gate: bool,
        trigger_serial: float,
        parameters: RivetParameters | None = None,
    ) -> tuple[float, float]:
        p = parameters or RivetParameters()
        target_pitch = pitch + 12.0 * p.octave + p.fine
        if not self.started:
            self.started = True
            self.pitch_state = target_pitch
            self.previous_trigger = trigger_serial
        # Legato selects single triggering; glide is independent of it.
        trigger_rise = trigger_serial > self.previous_trigger
        trigger = gate and (not self.previous_gate or (trigger_rise and not p.legato))
        if p.glide > 0.001:
            glide_seconds = 0.0015 * (2000.0 ** clamp(p.glide / 10.0, 0.0, 1.0))
            self.pitch_state += (1.0 - math.exp(-1.0 / (glide_seconds * self.sample_rate))) * (
                target_pitch - self.pitch_state)
        else:
            self.pitch_state = target_pitch

        seconds = self.contour_seconds
        fenv = self.filter_env.process(gate, trigger, seconds(p.filter_attack), seconds(p.filter_decay),
                                       p.filter_sustain, p.filter_release)
        aenv = self.amp_env.process(gate, trigger, seconds(p.amp_attack), seconds(p.amp_decay),
                                    p.amp_sustain, p.amp_release)
        drift = [source.next(p.drift) for source in self.drifts]

        keyboard3, tune3 = self.pitch_state, p.oscillator_detune[2]
        if p.lfo_mode:
            keyboard3, tune3 = self.LFO_KEY, p.oscillator_detune[2] * self.LFO_TUNE_SCALE
        keys = (self.pitch_state, self.pitch_state, keyboard3)
        tunes = (0.0, p.oscillator_detune[1], tune3)
        base = [
            self._frequency(keys[i] + self.RANGE_SEMITONES[p.oscillator_range[i]] + tunes[i] + drift[i]
                            + PITCH_CENTS[i][p.oscillator_wave[i]] * 0.01) / self.internal_rate
            for i in range(3)
        ]
        gains = [
            GAIN_CALIBRATION[i][p.oscillator_wave[i]] * self._mixer_gain(p.oscillator_level[i])
            * (1.0 if p.oscillator_on[i] else MIX_BLEED)
            for i in range(3)
        ]
        noise_gain = self._mixer_gain(p.noise_level)
        amount = clamp(p.mod_amount / 10.0, 0.0, 1.0)
        source_mix = clamp(p.mod_mix / 10.0, 0.0, 1.0)
        pitch_depth = amount * amount * self.PITCH_MOD_SEMITONES if p.pitch_mod else 0.0
        filter_depth = amount * amount * self.FILTER_MOD_SEMITONES if p.filter_mod else 0.0
        polarity = 1.0 if p.filter_polarity == 0 else -1.0
        tracking = self.KEYTRACK[int(clamp(float(p.keytrack), 0.0, 3.0))]
        modulation = (self.pitch_state - 60.0) * tracking + polarity * self.CONTOUR_SEMITONES * clamp(p.contour / 10.0, 0.0, 1.0) * fenv
        filter_frequency = self.cutoff_from_knob(p.cutoff) * 2.0 ** (modulation / 12.0)
        increment3 = clamp(base[2], 1.0e-8, 0.45)
        output = 0.0

        for _ in range(self.factor):
            self.noise_state = lcg(self.noise_state)
            white = white_from(self.noise_state)
            pink = self.pink.process(white)
            wave3 = oscillator_wave(2, p.oscillator_wave[2], self.phases[2], increment3)
            mod_signal = wave3 + source_mix * (pink - wave3)
            ratio = 2.0 ** (pitch_depth * mod_signal / 12.0) if pitch_depth > 0.0 else 1.0
            increment1 = clamp(base[0] * ratio, 1.0e-8, 0.45)
            increment2 = clamp(base[1] * ratio, 1.0e-8, 0.45)
            mixed = oscillator_wave(0, p.oscillator_wave[0], self.phases[0], increment1) * gains[0]
            mixed += oscillator_wave(1, p.oscillator_wave[1], self.phases[1], increment2) * gains[1]
            mixed += wave3 * gains[2]
            self.increments = (increment1, increment2, increment3)
            for index, increment in enumerate(self.increments):
                self.phases[index] = (self.phases[index] + increment) % 1.0
            mixed += (white if p.noise_type == 0 else pink) * noise_gain

            feedback = self.feedback_sample
            if p.feedback_type == 0:
                feedback = fast_tanh(feedback * 2.3)
            else:
                feedback = feedback / (1.0 + 1.7 * abs(feedback))
            driven = self._load(0.23 * mixed, p.load) + feedback * clamp(p.feedback / 10.0, 0.0, 1.0) * 0.72

            cutoff = filter_frequency
            if filter_depth > 0.0:
                cutoff *= 2.0 ** (filter_depth * mod_signal / 12.0)
            filtered = self.filter.process(0.08 * driven, cutoff, p.resonance / 10.0) / 0.08
            vca = fast_tanh(filtered * (0.8 + 0.35 * aenv)) * aenv
            self.feedback_sample = vca
            output = self.decimator.process(vca) if self.factor > 1 else vca

        self.previous_gate = gate
        self.previous_trigger = trigger_serial
        # AC-coupled output with a 5 Hz corner.
        self.block_y = output - self.block_x + (1.0 - 10.0 * math.pi / self.sample_rate) * self.block_y
        self.block_x = output
        output = self.block_y * clamp(p.master / 10.0, 0.0, 1.0)
        return output, output


def render(
    events: Iterable[tuple[float, bool, float]],
    sample_rate: float = 48000.0,
    parameters: RivetParameters | None = None,
) -> list[tuple[float, float]]:
    voice = RivetVoice(sample_rate)
    return [voice.process_sample(pitch, gate, trigger, parameters) for pitch, gate, trigger in events]
