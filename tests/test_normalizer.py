"""Offline DSP and builder contract tests for Normalizer."""

from __future__ import annotations

import importlib.util
import math
import sys
import unittest
import zipfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
NORMALIZER_DIR = PROJECT_ROOT / "devices" / "normalizer"


def load_module(name: str, path: Path):
    specification = importlib.util.spec_from_file_location(name, path)
    if specification is None or specification.loader is None:
        raise RuntimeError(f"could not load {path}")
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


reference = load_module("normalizer_reference", NORMALIZER_DIR / "reference.py")
builder = load_module("normalizer_build", NORMALIZER_DIR / "build.py")


class KWeightingTests(unittest.TestCase):
    def test_48_khz_coefficients_match_bs_1770(self) -> None:
        shelf, rlb = reference.k_weighting_coefficients(48_000.0)
        expected_shelf = (
            1.53512485958697,
            -2.69169618940638,
            1.19839281085285,
            -1.69065929318241,
            0.73248077421585,
        )
        expected_rlb = (
            1.0,
            -2.0,
            1.0,
            -1.99004745483398,
            0.99007225036621,
        )
        for actual, expected in zip(vars(shelf).values(), expected_shelf):
            self.assertAlmostEqual(actual, expected, places=13)
        for actual, expected in zip(vars(rlb).values(), expected_rlb):
            self.assertAlmostEqual(actual, expected, places=13)

    def test_coefficients_are_stable_at_all_supported_rates(self) -> None:
        for sample_rate in (44_100, 48_000, 88_200, 96_000, 176_400, 192_000):
            with self.subTest(sample_rate=sample_rate):
                for coefficients in reference.k_weighting_coefficients(sample_rate):
                    self.assertLess(abs(coefficients.a2), 1.0)
                    self.assertLess(abs(coefficients.a1), 2.0)

    def test_mono_loudness_matches_filter_response_at_supported_rates(self) -> None:
        frequency = 1_000.0
        amplitude = 0.1
        for sample_rate in (44_100, 48_000, 88_200, 96_000, 176_400, 192_000):
            with self.subTest(sample_rate=sample_rate):
                shelf, rlb = reference.k_weighting_coefficients(sample_rate)

                def magnitude(coefficients):
                    omega = 2.0 * math.pi * frequency / sample_rate
                    z1 = complex(math.cos(-omega), math.sin(-omega))
                    z2 = z1 * z1
                    numerator = (
                        coefficients.b0
                        + coefficients.b1 * z1
                        + coefficients.b2 * z2
                    )
                    denominator = 1.0 + coefficients.a1 * z1 + coefficients.a2 * z2
                    return abs(numerator / denominator)

                expected_energy = (
                    amplitude * amplitude * 0.5 * magnitude(shelf) ** 2 * magnitude(rlb) ** 2
                )
                expected_lufs = -0.691 + 10.0 * math.log10(expected_energy)
                meter = reference.LoudnessController(sample_rate, channels=1)
                for index in range(sample_rate * 4):
                    sample = amplitude * math.sin(
                        2.0 * math.pi * frequency * index / sample_rate
                    )
                    meter.process_frame((sample,))
                self.assertAlmostEqual(meter.current_lufs, expected_lufs, places=5)

    def test_stereo_loudness_matches_filter_response_at_supported_rates(self) -> None:
        frequency = 1_000.0
        amplitude = 0.1
        for sample_rate in (44_100, 48_000, 88_200, 96_000, 176_400, 192_000):
            with self.subTest(sample_rate=sample_rate):
                shelf, rlb = reference.k_weighting_coefficients(sample_rate)

                def magnitude(coefficients):
                    omega = 2.0 * math.pi * frequency / sample_rate
                    z1 = complex(math.cos(-omega), math.sin(-omega))
                    z2 = z1 * z1
                    numerator = (
                        coefficients.b0
                        + coefficients.b1 * z1
                        + coefficients.b2 * z2
                    )
                    denominator = 1.0 + coefficients.a1 * z1 + coefficients.a2 * z2
                    return abs(numerator / denominator)

                expected_energy = (
                    2.0
                    * amplitude
                    * amplitude
                    * 0.5
                    * magnitude(shelf) ** 2
                    * magnitude(rlb) ** 2
                )
                expected_lufs = -0.691 + 10.0 * math.log10(expected_energy)
                meter = reference.LoudnessController(sample_rate, channels=2)
                for index in range(sample_rate * 4):
                    sample = amplitude * math.sin(
                        2.0 * math.pi * frequency * index / sample_rate
                    )
                    meter.process_frame((sample, sample))
                self.assertAlmostEqual(meter.current_lufs, expected_lufs, places=5)


class LoudnessTests(unittest.TestCase):
    def test_silence_is_not_ready_until_three_seconds(self) -> None:
        meter = reference.LoudnessController(10_000, channels=1)
        for _ in range(29_999):
            meter.process_frame((0.0,))
        self.assertFalse(meter.ready)
        self.assertEqual(meter.current_lufs, reference.LUFS_FLOOR)
        self.assertEqual(meter.held_max_lufs, reference.LUFS_FLOOR)
        meter.process_frame((0.0,))
        self.assertTrue(meter.ready)
        self.assertEqual(meter.current_lufs, reference.LUFS_FLOOR)

    def test_updates_run_at_ten_hz_with_thirty_block_window(self) -> None:
        meter = reference.LoudnessController(10_000, channels=1)
        updates = meter.process((0.0,) for _ in range(35_000))
        self.assertEqual(updates, 35)
        self.assertTrue(meter.ready)
        self.assertEqual(meter.valid_blocks, 30)

    def test_stereo_channel_weights_are_one_each(self) -> None:
        mono = reference.LoudnessController(10_000, channels=1)
        stereo = reference.LoudnessController(10_000, channels=2)
        frequency = 100.0
        for index in range(40_000):
            sample = 0.1 * math.sin(2.0 * math.pi * frequency * index / 10_000)
            mono.process_frame((sample,))
            stereo.process_frame((sample, sample))
        self.assertAlmostEqual(
            stereo.current_lufs - mono.current_lufs,
            10.0 * math.log10(2.0),
            places=8,
        )

    def test_max_hold_only_increases_and_reset_clears_it(self) -> None:
        meter = reference.LoudnessController(10_000, channels=1)
        for level in (0.01, 0.1, 0.01):
            for index in range(30_000):
                sample = level * math.sin(2.0 * math.pi * 100.0 * index / 10_000)
                meter.process_frame((sample,))
        self.assertGreater(meter.held_max_lufs, meter.current_lufs)
        meter.reset()
        self.assertFalse(meter.ready)
        self.assertEqual(meter.held_max_lufs, reference.LUFS_FLOOR)


class NormalizeTests(unittest.TestCase):
    def test_normalize_accounts_for_manual_gain(self) -> None:
        auto, limited = reference.normalize_gain(-7.0, -12.0, 2.0, ready=True)
        self.assertEqual(auto, 3.0)
        self.assertFalse(limited)

    def test_normalize_clamps_to_36_db_and_reports_limit(self) -> None:
        self.assertEqual(
            reference.normalize_gain(-7.0, -100.0, 0.0, ready=True),
            (36.0, True),
        )
        self.assertEqual(
            reference.normalize_gain(-36.0, 0.0, 20.0, ready=True),
            (-36.0, True),
        )

    def test_normalize_rejects_incomplete_window(self) -> None:
        with self.assertRaises(ValueError):
            reference.normalize_gain(-14.0, -20.0, 0.0, ready=False)


class ClipperTests(unittest.TestCase):
    def test_hard_clip_is_symmetric_and_sample_exact(self) -> None:
        ceiling = reference.db_to_amplitude(-0.1)
        self.assertEqual(reference.pcm_hard_clip(2.0, -0.1), ceiling)
        self.assertEqual(reference.pcm_hard_clip(-2.0, -0.1), -ceiling)
        self.assertEqual(reference.pcm_hard_clip(0.25, -0.1), 0.25)

    def test_all_public_ceiling_examples_are_sample_exact(self) -> None:
        for ceiling_dbfs in (-0.1, 0.0, -10.0):
            with self.subTest(ceiling_dbfs=ceiling_dbfs):
                ceiling = reference.db_to_amplitude(ceiling_dbfs)
                clipper = reference.GainClipper(48_000)
                output = clipper.process_frame(
                    (2.0, -2.0), ceiling_dbfs=ceiling_dbfs
                )
                self.assertEqual(output, (ceiling, -ceiling))
                self.assertEqual(clipper.output_peak, ceiling)

    def test_clip_off_is_transparent(self) -> None:
        self.assertEqual(reference.pcm_hard_clip(2.0, -24.0, False), 2.0)

    def test_stereo_channels_are_clipped_independently(self) -> None:
        clipper = reference.GainClipper(1_000)
        output = clipper.process_frame((2.0, -0.25), ceiling_dbfs=0.0)
        self.assertEqual(output, (1.0, -0.25))
        self.assertTrue(clipper.clip_active)

    def test_clip_hold_lasts_half_a_second(self) -> None:
        clipper = reference.GainClipper(1_000)
        clipper.process_frame((2.0,), ceiling_dbfs=0.0)
        for _ in range(499):
            clipper.process_frame((0.0,), ceiling_dbfs=0.0)
            self.assertTrue(clipper.clip_active)
        clipper.process_frame((0.0,), ceiling_dbfs=0.0)
        self.assertFalse(clipper.clip_active)

    def test_gain_reaches_target_after_ten_milliseconds(self) -> None:
        clipper = reference.GainClipper(1_000)
        clipper.set_gain(6.0, 0.0)
        output = ()
        for _ in range(10):
            output = clipper.process_frame((0.25,), clip_enabled=False)
        self.assertAlmostEqual(output[0], 0.25 * reference.db_to_amplitude(6.0))
        self.assertEqual(clipper.ramp_remaining, 0)


class BuilderContractTests(unittest.TestCase):
    def test_public_identity_and_parameter_contract_are_stable(self) -> None:
        self.assertEqual(builder.DEVICE_NAME, "Normalizer")
        self.assertEqual(builder.DEVICE_UUID, "352e23c1-a182-595f-b474-411560046d37")
        observed = {
            item.name: (item.minimum, item.maximum, item.default)
            for item in builder.PARAMETERS
        }
        self.assertEqual(observed["Gain"], (-36.0, 36.0, 0.0))
        self.assertEqual(observed["Target"], (-36.0, 0.0, -14.0))
        self.assertEqual(observed["Auto Gain"], (-36.0, 36.0, 0.0))
        self.assertEqual(observed["Ceiling"], (-24.0, 0.0, -0.1))

    def test_port_kinds_match_bitwig_61_runtime_enum(self) -> None:
        self.assertEqual(builder.NITRO_AUDIO_PORT_KIND, 1)
        self.assertEqual(builder.NITRO_EVENT_PORT_KIND, 2)
        self.assertEqual(builder.NITRO_VALUE_PORT_KIND, 3)
        auto_gain_request = builder.LOUDNESS_OUTPUTS[3]
        self.assertEqual(auto_gain_request.kind, builder.NITRO_EVENT_PORT_KIND)
        self.assertEqual(auto_gain_request.event_size, 4)
        self.assertEqual(auto_gain_request.event_type, "f32")

    def test_reviewed_template_build_is_deterministic_when_available(self) -> None:
        archive = Path.home() / "Downloads" / builder.ARCHIVE_NAME
        if not archive.exists():
            self.skipTest("reviewed local template archive is unavailable")
        with zipfile.ZipFile(archive) as package:
            template = package.read(builder.TEMPLATE_MEMBER)
        gain_source = (NORMALIZER_DIR / "gain_clipper.nitro").read_text(encoding="utf-8")
        loudness_source = (NORMALIZER_DIR / "loudness_controller.nitro").read_text(
            encoding="utf-8"
        )
        trigger_source = (NORMALIZER_DIR / "trigger_counter.nitro").read_text(
            encoding="utf-8"
        )
        first, manifest = builder.build(
            template, gain_source, loudness_source, trigger_source
        )
        second, _ = builder.build(template, gain_source, loudness_source, trigger_source)
        self.assertEqual(first, second)
        self.assertEqual(manifest["output_sha256"], builder.sha256(first))
        self.assertFalse(manifest["persisted_nitro_port_metadata"])


if __name__ == "__main__":
    unittest.main()
