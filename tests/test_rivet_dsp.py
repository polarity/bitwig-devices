"""Offline acceptance tests for the scalar Rivet DSP specification."""
from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "components/rivet"))

from reference import (  # noqa: E402
    ADSContour,
    Decimator,
    DeterministicDrift,
    GAIN_CALIBRATION,
    MIX_BLEED,
    MonoNoteStack,
    PinkNoise,
    PolyBlepOscillator,
    RivetParameters,
    RivetVoice,
    ZDFLadder,
    fast_tanh,
    fast_tanh_derivative,
    lcg,
    white_from,
)

TAU_TEST = 2.0 * math.pi


class RivetMathTests(unittest.TestCase):
    def test_tanh_approximation_and_derivative_are_finite(self):
        for index in range(-300, 301):
            value = index / 100.0
            self.assertTrue(math.isfinite(fast_tanh(value)))
            self.assertTrue(math.isfinite(fast_tanh_derivative(value)))
            self.assertLessEqual(abs(fast_tanh(value) - math.tanh(value)), 0.024)
        epsilon = 1.0e-5
        for value in (-2.0, -0.7, 0.0, 0.8, 2.1):
            numerical = (fast_tanh(value + epsilon) - fast_tanh(value - epsilon)) / (2.0 * epsilon)
            self.assertAlmostEqual(numerical, fast_tanh_derivative(value), places=4)

    def test_all_eighteen_oscillator_calibrations_are_active_and_bounded(self):
        self.assertEqual(sum(len(row) for row in GAIN_CALIBRATION), 18)
        for oscillator in range(3):
            for waveform in range(6):
                source = PolyBlepOscillator(48000.0, oscillator, phase=0.173)
                samples = [source.process(440.0, waveform) for _ in range(4096)]
                self.assertTrue(all(math.isfinite(value) for value in samples))
                self.assertGreater(max(samples) - min(samples), 0.2)
                # A DC-free narrow pulse peaks at 1.75 before calibration.
                self.assertLess(max(abs(value) for value in samples), 1.8)
                if waveform >= 3:
                    whole = round(48000.0 / 440.0 * 40)
                    self.assertLess(abs(float(np.mean(samples[:whole]))), 0.02)
                expected_phase = (0.173 + 4096 * 440.0 * 2.0 ** (
                    __import__("reference").PITCH_CENTS[oscillator][waveform] / 1200.0
                ) / 48000.0) % 1.0
                self.assertAlmostEqual(source.phase, expected_phase, places=9)

    def test_harmonic_and_alias_census_for_all_eighteen_waveforms(self):
        sample_rate = 48000.0
        frequency = 187.5
        size = 8192
        window = np.hanning(size)
        for oscillator in range(3):
            for waveform in range(6):
                with self.subTest(oscillator=oscillator, waveform=waveform):
                    source = PolyBlepOscillator(sample_rate, oscillator)
                    rendered = np.array([
                        source.process(frequency, waveform) for _ in range(size * 2)
                    ][size:])
                    spectrum = np.abs(np.fft.rfft(rendered * window))
                    calibrated_frequency = frequency * 2.0 ** (
                        __import__("reference").PITCH_CENTS[oscillator][waveform] / 1200.0
                    )
                    fundamental = int(round(calibrated_frequency * size / sample_rate))
                    harmonics = [
                        spectrum[min(len(spectrum) - 1, fundamental * harmonic)]
                        for harmonic in range(1, 41)
                    ]
                    alias_start = int(0.45 * len(spectrum))
                    alias_ratio = float(np.sum(spectrum[alias_start:] ** 2) / np.sum(spectrum[1:] ** 2))
                    self.assertTrue(all(math.isfinite(value) for value in harmonics))
                    self.assertGreater(max(spectrum[max(1, fundamental - 1):fundamental + 2]), 1.0)
                    self.assertLess(abs(float(np.mean(rendered))), 0.85)
                    self.assertLess(alias_ratio, 0.02)

    def test_mixer_bleed_matches_measured_floor(self):
        self.assertAlmostEqual(20.0 * math.log10(MIX_BLEED), -47.701, places=3)
        self.assertAlmostEqual(RivetVoice._mixer_gain(0.0), MIX_BLEED, places=12)
        self.assertAlmostEqual(RivetVoice._mixer_gain(10.0), 1.0, places=12)

    def test_measured_cutoff_anchor_points_are_preserved(self):
        anchors = {3.0: 141.0, 4.0: 317.0, 5.0: 677.0, 6.0: 1610.0,
                   7.0: 2844.0, 8.0: 4759.0}
        for control, expected in anchors.items():
            actual = RivetVoice.cutoff_from_knob(control)
            self.assertLess(abs(actual - expected) / expected, 0.10)

    def test_lp4_cutoff_targets_the_complete_four_pole_output(self):
        sample_rate = 96000.0
        amplitude = 0.00001
        for cutoff in (141.0, 677.0, 4759.0, 20000.0):
            with self.subTest(cutoff=cutoff):
                ladder = ZDFLadder(sample_rate)
                # Use an integer number of periods after settling so the RMS
                # estimate tests the nonlinear solver as well as its formula.
                period = max(5, round(sample_rate / cutoff))
                settle = period * 8
                measure = period * 24
                energy = 0.0
                for index in range(settle + measure):
                    value = amplitude * math.sin(2.0 * math.pi * cutoff * index / sample_rate)
                    output = ladder.process(value, cutoff, 0.0)
                    if index >= settle:
                        energy += output * output
                gain = math.sqrt(energy / measure) / (amplitude / math.sqrt(2.0))
                self.assertAlmostEqual(20.0 * math.log10(gain), -3.0103, delta=0.18)

    def test_drift_is_seeded_and_deterministic(self):
        left = DeterministicDrift(48000.0, 1234)
        right = DeterministicDrift(48000.0, 1234)
        other = DeterministicDrift(48000.0, 4321)
        a = [left.next(1.0) for _ in range(2000)]
        b = [right.next(1.0) for _ in range(2000)]
        c = [other.next(1.0) for _ in range(2000)]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_drift_depth_is_audible_and_bounded(self):
        # The earlier unnormalised filter produced about 0.008 cents at full
        # depth. Full drift must be a few cents RMS; zero drift must be silent.
        source = DeterministicDrift(1000.0, 77)
        full = np.array([source.next(100.0) for _ in range(400000)])
        cents = full * 100.0
        self.assertGreater(float(np.std(cents)), 3.0)
        self.assertLess(float(np.std(cents)), 7.0)
        self.assertLess(float(np.max(np.abs(cents))), 30.0)
        self.assertEqual(DeterministicDrift(1000.0, 77).next(0.0), 0.0)

    def test_pink_noise_falls_three_decibels_per_octave(self):
        rate = 176400.0
        pink = PinkNoise(rate)
        state = 12345
        rendered = np.empty(1 << 18)
        for index in range(len(rendered)):
            state = lcg(state)
            rendered[index] = pink.process(white_from(state))
        spectrum = np.abs(np.fft.rfft(rendered * np.hanning(len(rendered)))) ** 2
        bins = np.fft.rfftfreq(len(rendered), 1.0 / rate)

        def band(low, high):
            return 10.0 * math.log10(float(np.mean(spectrum[(bins >= low) & (bins < high)])))

        # Three poles approximate the slope from 50 Hz to about 12 kHz.
        for low in (100.0, 400.0, 1600.0, 3200.0):
            slope = band(low * 2.0, low * 4.0) - band(low, low * 2.0)
            self.assertAlmostEqual(slope, -3.0, delta=1.5)

    def test_decimator_passband_and_stopband(self):
        for factor in (2, 4):
            for ratio, low, high in ((0.1, -0.2, 0.2), (0.44, -0.4, 0.2), (0.6, -200.0, -60.0),
                                     (0.9, -200.0, -60.0)):
                decimator = Decimator(factor)
                size = 4000
                energy = 0.0
                for index in range(size):
                    value = decimator.process(math.sin(TAU_TEST * ratio * index / factor))
                    if index >= size // 2:
                        energy += value * value
                gain = 10.0 * math.log10(max(energy / (size // 2) * 2.0, 1.0e-30))
                self.assertGreater(gain, low, (factor, ratio))
                self.assertLess(gain, high, (factor, ratio))


class RivetStateTests(unittest.TestCase):
    def test_last_note_priority_duplicates_and_fallback(self):
        notes = MonoNoteStack()
        notes.note_on(48)
        notes.note_on(55)
        notes.note_on(55)
        self.assertEqual(notes.pitch, 55)
        self.assertEqual(notes.trigger_serial, 3)
        notes.note_off(55)
        self.assertEqual(notes.pitch, 55)
        notes.note_off(55)
        self.assertEqual(notes.pitch, 48)
        notes.pitch_bend = 1.5
        self.assertEqual(notes.pitch, 49.5)
        notes.note_off(48)
        self.assertFalse(notes.gate)

    def test_envelope_reattack_and_release_decay_link(self):
        envelope = ADSContour(1000.0)
        envelope.process(True, True, 0.02, 0.1, 0.25, True)
        for _ in range(80):
            envelope.process(True, False, 0.02, 0.1, 0.25, True)
        before = envelope.level
        self.assertLess(before, 0.9)
        after = envelope.process(True, True, 0.02, 0.1, 0.25, True)
        self.assertGreaterEqual(after, before)
        self.assertTrue(envelope.attacking)
        release = ADSContour(1000.0)
        release.level = 1.0
        value = release.process(False, False, 0.02, 0.1, 0.25, True)
        expected = math.exp(-1.0 / (0.1 * 1000.0))
        self.assertAlmostEqual(value, expected, places=8)
        # A disabled release is a short discharge, not a step to zero.
        release.level = 1.0
        value = release.process(False, False, 0.02, 0.1, 0.25, False)
        self.assertAlmostEqual(value, math.exp(-1.0 / (0.004 * 1000.0)), places=8)
        for _ in range(60):
            value = release.process(False, False, 0.02, 0.1, 0.25, False)
        self.assertEqual(value, 0.0)

    def test_attack_control_is_the_time_to_the_peak(self):
        # The earlier contour approached 1.0 asymptotically and needed about
        # seven times the control value.
        for seconds in (0.006, 0.05, 0.5):
            envelope = ADSContour(48000.0)
            samples = 0
            trigger = True
            while envelope.process(True, trigger, seconds, 1.0, 1.0, True) < 1.0:
                trigger = False
                samples += 1
                self.assertLess(samples, 48000)
            self.assertAlmostEqual(samples / 48000.0, seconds, delta=seconds * 0.02 + 0.0001)
            self.assertFalse(envelope.attacking)

    def test_ladder_is_finite_at_extremes_and_exposes_four_taps(self):
        for sample_rate in (44100.0, 48000.0, 88200.0, 96000.0, 192000.0):
            ladder = ZDFLadder(sample_rate)
            for cutoff in (8.0, 30.0, 141.0, 4759.0, sample_rate * 0.44):
                for resonance in (0.0, 0.5, 1.0):
                    for value in (-4.0, -1.0, 0.0, 1.0, 4.0):
                        output = ladder.process(value, cutoff, resonance)
                        self.assertTrue(math.isfinite(output))
                        self.assertEqual(len(ladder.taps), 4)
                        self.assertTrue(all(math.isfinite(tap) for tap in ladder.taps))

    def test_voice_sample_rates_stereo_and_feedback_modes(self):
        for sample_rate in (44100.0, 48000.0, 88200.0, 96000.0, 192000.0):
            for mode in (0, 1):
                parameters = RivetParameters(feedback=8.0, feedback_type=mode)
                voice = RivetVoice(sample_rate, seed=99)
                values = [voice.process_sample(48.0, True, 1.0, parameters) for _ in range(1200)]
                expected = 4 if sample_rate < 88200.0 else (2 if sample_rate < 176400.0 else 1)
                self.assertEqual(voice.factor, expected)
                self.assertGreaterEqual(voice.internal_rate, 176400.0)
                self.assertTrue(all(math.isfinite(left) and left == right for left, right in values))
                self.assertGreater(max(abs(left) for left, _ in values), 1.0e-6)

    def test_legato_glide_is_stateful_and_non_legato_retriggers(self):
        legato = RivetVoice(48000.0)
        params = RivetParameters(legato=True, glide=8.0)
        for _ in range(2000):
            legato.process_sample(48.0, True, 1.0, params)
        self.assertEqual(legato.pitch_state, 48.0)
        self.assertFalse(legato.amp_env.attacking)
        legato.process_sample(60.0, True, 2.0, params)
        self.assertGreater(legato.pitch_state, 48.0)
        self.assertLess(legato.pitch_state, 60.0)
        self.assertFalse(legato.amp_env.attacking)

        retrigger = RivetVoice(48000.0)
        non_legato = RivetParameters(legato=False, glide=8.0)
        for _ in range(2000):
            retrigger.process_sample(48.0, True, 1.0, non_legato)
        self.assertFalse(retrigger.amp_env.attacking)
        retrigger.process_sample(55.0, True, 2.0, non_legato)
        self.assertTrue(retrigger.amp_env.attacking)
        # Glide no longer depends on legato or on a held gate.
        self.assertGreater(retrigger.pitch_state, 48.0)
        self.assertLess(retrigger.pitch_state, 55.0)
        detached = RivetVoice(48000.0)
        for _ in range(200):
            detached.process_sample(48.0, True, 1.0, non_legato)
        for _ in range(200):
            detached.process_sample(48.0, False, 1.0, non_legato)
        detached.process_sample(60.0, True, 2.0, non_legato)
        self.assertLess(detached.pitch_state, 60.0)
        instant = RivetVoice(48000.0)
        off = RivetParameters(glide=0.0)
        instant.process_sample(48.0, True, 1.0, off)
        instant.process_sample(60.0, True, 2.0, off)
        self.assertEqual(instant.pitch_state, 60.0)


def render_voice(parameters, pitch=45.0, sample_rate=44100.0, seconds=0.9):
    voice = RivetVoice(sample_rate)
    count = int(sample_rate * seconds)
    return voice, np.array([voice.process_sample(pitch, True, 1.0, parameters)[0] for _ in range(count)])


class RivetToneTests(unittest.TestCase):
    """End-to-end checks for the defects that made the voice sound dull."""

    def test_open_filter_saw_keeps_its_harmonics(self):
        # A hidden 143 Hz smoother once removed about 6 dB per octave more.
        parameters = RivetParameters(
            oscillator_on=(True, False, False), oscillator_level=(7.0, 0.0, 0.0), cutoff=10.0,
            contour=0.0, resonance=0.0, load=0.0, keytrack=0, drift=0.0)
        _, rendered = render_voice(parameters)
        segment = rendered[-16384:]
        spectrum = np.abs(np.fft.rfft(segment * np.hanning(len(segment))))
        frequency = 110.0 * 2.0 ** (-0.7 / 1200.0)

        def level(harmonic):
            index = int(round(harmonic * frequency * len(segment) / 44100.0))
            return 20.0 * math.log10(float(spectrum[index - 2:index + 3].max()))

        for harmonic in (2, 4, 8, 16):
            expected = -20.0 * math.log10(harmonic)
            self.assertAlmostEqual(level(harmonic) - level(1), expected, delta=3.0)

    def test_pulse_waves_leave_no_offset_at_the_output(self):
        for waveform in (3, 4, 5):
            parameters = RivetParameters(
                oscillator_on=(True, False, False), oscillator_wave=(waveform, 3, 2), cutoff=10.0,
                contour=0.0, drift=0.0)
            _, rendered = render_voice(parameters)
            steady = rendered[len(rendered) // 2:]
            self.assertLess(abs(float(np.mean(steady))), 0.02 * float(np.std(steady)) + 0.001)

    def test_default_patch_attack_is_fast_and_output_is_bounded(self):
        _, rendered = render_voice(RivetParameters())
        self.assertTrue(np.all(np.isfinite(rendered)))
        envelope = np.abs(rendered)
        peak = float(envelope[:8820].max())
        self.assertGreater(peak, 0.05)
        self.assertLess(float(envelope.max()), 1.0)
        self.assertLess(int(np.argmax(envelope > 0.9 * peak)) / 44100.0, 0.02)

    def test_oscillators_drift_independently(self):
        voice = RivetVoice(1000.0)
        parameters = RivetParameters(drift=100.0, oscillator_range=(0, 0, 0), glide=0.0)
        ratios = []
        for _ in range(20000):
            voice.process_sample(60.0, True, 1.0, parameters)
            ratios.append(1200.0 * math.log2(voice.increments[1] / voice.increments[0]))
        detune = np.array(ratios[2000:])
        self.assertGreater(float(np.std(detune)), 1.0)

    def test_lfo_mode_gives_keyboard_independent_vibrato(self):
        parameters = RivetParameters(lfo_mode=True, oscillator_range=(3, 3, 0), mod_amount=3.0,
                                     drift=0.0, glide=0.0)
        results = []
        for pitch in (45.0, 69.0):
            voice = RivetVoice(44100.0)
            increments = []
            for _ in range(22050):
                voice.process_sample(pitch, True, 1.0, parameters)
                increments.append(voice.increments)
            increments = np.array(increments)
            cents = 1200.0 * np.log2(increments[:, 0] / np.exp(np.mean(np.log(increments[:, 0]))))
            results.append((float(np.max(np.abs(cents))), float(increments[0, 2])))
        depth = 0.3 * 0.3 * 12.0 * 100.0
        for peak, _ in results:
            self.assertAlmostEqual(peak, depth, delta=depth * 0.25)
        # Oscillator 3 ignores the keyboard: about 4.09 Hz for both notes.
        self.assertEqual(results[0][1], results[1][1])
        self.assertAlmostEqual(results[0][1] * 176400.0, 4.09, delta=0.05)

        still = RivetVoice(44100.0)
        off = RivetParameters(lfo_mode=True, oscillator_range=(3, 3, 0), mod_amount=3.0,
                              pitch_mod=False, drift=0.0, glide=0.0)
        values = set()
        for _ in range(2000):
            still.process_sample(45.0, True, 1.0, off)
            values.add(still.increments[0])
        self.assertEqual(len(values), 1)

    def test_contour_dials_favour_short_times_and_reach_eight_octaves(self):
        seconds = RivetVoice.contour_seconds
        self.assertAlmostEqual(seconds(0.0), 0.001, places=9)
        self.assertAlmostEqual(seconds(10.0), 10.0, places=6)
        # Two thirds of the travel covers everything up to half a second.
        self.assertAlmostEqual(seconds(6.75), 0.5, delta=0.01)
        defaults = RivetParameters()
        self.assertAlmostEqual(seconds(defaults.amp_attack), 0.006, delta=0.0003)
        self.assertAlmostEqual(seconds(defaults.filter_attack), 0.012, delta=0.0003)
        self.assertAlmostEqual(seconds(defaults.filter_decay), 0.18, delta=0.003)
        self.assertAlmostEqual(seconds(defaults.amp_decay), 0.22, delta=0.003)
        self.assertEqual(RivetVoice.CONTOUR_SEMITONES, 96.0)
        # The default contour keeps its earlier depth of 19.2 semitones.
        self.assertAlmostEqual(defaults.contour / 10.0 * RivetVoice.CONTOUR_SEMITONES, 19.2, places=9)

    def test_filter_modulation_and_keytrack_steps(self):
        self.assertEqual(RivetVoice.KEYTRACK, (0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0))
        base = RivetParameters(lfo_mode=True, oscillator_range=(3, 3, 0), cutoff=5.0, contour=0.0,
                               pitch_mod=False, drift=0.0)
        _, plain = render_voice(base, seconds=0.6)
        moving = RivetParameters(**{**base.__dict__, "filter_mod": True, "mod_amount": 6.0})
        _, modulated = render_voice(moving, seconds=0.6)
        self.assertTrue(np.all(np.isfinite(modulated)))
        self.assertGreater(float(np.max(np.abs(modulated - plain))), 0.01)


if __name__ == "__main__":
    unittest.main()
