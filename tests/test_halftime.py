"""Offline contract tests for the Halftime device builder and DSP formulas."""

from __future__ import annotations

import importlib.util
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HALFTIME_DIR = PROJECT_ROOT / "devices" / "halftime"


def load_module(name: str, path: Path):
    """Load one repository module without requiring package marker files."""
    specification = importlib.util.spec_from_file_location(name, path)
    if specification is None or specification.loader is None:
        raise RuntimeError(f"could not load {path}")
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


reference = load_module("halftime_reference", HALFTIME_DIR / "reference.py")
legacy_document = load_module("legacy_document", HALFTIME_DIR / "legacy_document.py")
sys.path.insert(0, str(HALFTIME_DIR))
builder = load_module("halftime_build", HALFTIME_DIR / "build.py")


class PlaybackMathTests(unittest.TestCase):
    def test_octave_rates_are_exact(self) -> None:
        self.assertEqual(reference.semitones_to_rate(0.0), 1.0)
        self.assertEqual(reference.semitones_to_rate(-12.0), 0.5)
        self.assertEqual(reference.semitones_to_rate(-24.0), 0.25)
        self.assertEqual(reference.semitones_to_rate(12.0), 2.0)
        self.assertEqual(reference.semitones_to_rate(24.0), 4.0)

    def test_rate_input_is_clamped(self) -> None:
        self.assertEqual(reference.semitones_to_rate(48.0), 4.0)
        self.assertEqual(reference.semitones_to_rate(-48.0), 0.25)

    def test_pitch_is_quantized_to_whole_semitones(self) -> None:
        self.assertEqual(
            reference.semitones_to_rate(-11.6),
            reference.semitones_to_rate(-12.0),
        )
        self.assertEqual(
            reference.semitones_to_rate(-11.4),
            reference.semitones_to_rate(-11.0),
        )

    def test_bar_lengths_map_to_host_frames(self) -> None:
        beats_per_frame = 120.0 / (60.0 * 48_000.0)
        for bars in range(1, 6):
            with self.subTest(bars=bars):
                self.assertEqual(
                    reference.required_frames(bars, 4.0, beats_per_frame),
                    bars * 96_000,
                )

    def test_twenty_four_second_capacity(self) -> None:
        self.assertEqual(reference.maximum_frames(48_000), 1_152_000)
        at_fifty_bpm = 50.0 / (60.0 * 48_000.0)
        at_forty_bpm = 40.0 / (60.0 * 48_000.0)
        self.assertEqual(
            reference.required_frames(5, 4.0, at_fifty_bpm),
            reference.maximum_frames(48_000),
        )
        self.assertGreater(
            reference.required_frames(5, 4.0, at_forty_bpm),
            reference.maximum_frames(48_000),
        )

    def test_ring_wrap(self) -> None:
        self.assertEqual(reference.wrap_index(-1, 8), 7)
        self.assertEqual(reference.wrap_index(8, 8), 0)
        self.assertEqual(reference.wrap_index(19, 8), 3)

    def test_hermite_interpolates_a_linear_ramp(self) -> None:
        value = reference.hermite4(-1.0, 0.0, 1.0, 2.0, 0.25)
        self.assertAlmostEqual(value, 0.25)

    def test_equal_power_mix_endpoints(self) -> None:
        self.assertEqual(reference.equal_power_gains(0.0), (1.0, 0.0))
        self.assertEqual(reference.equal_power_gains(100.0), (0.0, 1.0))
        dry, wet = reference.equal_power_gains(50.0)
        self.assertAlmostEqual(dry, math.sqrt(0.5))
        self.assertAlmostEqual(wet, math.sqrt(0.5))


class BuilderContractTests(unittest.TestCase):
    def test_legacy_panel_source_keeps_decimal_bars_on_an_audio_port(self) -> None:
        source = (HALFTIME_DIR / "halftime.nitro").read_text(encoding="utf-8")
        adapted = builder.legacy_audio_bars_source(source)
        self.assertIn("audio_inport f32 bars;", adapted)
        self.assertNotIn("value_inport i32 bars", adapted)
        self.assertIn("i32 selectedBars(f32 bars_value)", adapted)

    def test_public_identity_is_stable(self) -> None:
        self.assertEqual(builder.DEVICE_NAME, "Halftime")
        self.assertEqual(builder.DEVICE_UUID, "a98f3a6d-978a-5aff-aa7a-6eb7ba3e3ac4")

    def test_parameter_contract(self) -> None:
        observed = {
            item.name: (item.minimum, item.maximum, item.default)
            for item in builder.PARAMETERS
        }
        self.assertEqual(observed["Bars"], (1.0, 5.0, 1.0))
        self.assertEqual(observed["Pitch"], (-24.0, 24.0, 0.0))
        self.assertEqual(observed["Fade"], (5.0, 100.0, 20.0))
        self.assertEqual(observed["Mix"], (0.0, 100.0, 100.0))

    def test_parameter_ui_contract_has_centered_pitch_and_auto_scaling(self) -> None:
        self.assertEqual(builder.VALUE_ORIGIN_MINIMUM, 0)
        origins = {item.name: item.value_origin for item in builder.PARAMETERS}
        self.assertEqual(origins["Pitch"], builder.VALUE_ORIGIN_CENTER)
        self.assertTrue(all(origins[name] == builder.VALUE_ORIGIN_MINIMUM for name in ("Bars", "Fade", "Mix")))
        self.assertTrue(
            all(
                item.pixel_step_size == builder.AUTOMATIC_PIXEL_STEP
                for item in builder.PARAMETERS
            )
        )

    def test_lazy_parser_handles_escaped_braces_and_quotes(self) -> None:
        payload = (
            b'BtWg00010001-test{class:"meta",object_id:1,data:{"x":"{\\\"}"}}'
            b'{class:"float_core.device_contents(151)",object_id:1,data:{}}'
        )
        parsed = legacy_document.parse_legacy_document(payload)
        encoded = legacy_document.serialize_legacy_document(parsed)
        recovered = legacy_document.parse_legacy_document(encoded)
        self.assertEqual(recovered.metadata["data"]["x"], '{"}')
        self.assertEqual(encoded, legacy_document.serialize_legacy_document(recovered))

    def test_object_ids_are_renumbered_in_stream_order(self) -> None:
        graph = {
            "class": "root",
            "object_id": 1,
            "data": {
                "late": {
                    "class": "late",
                    "object_id": 9,
                    "data": {"target": {"object_ref": 4}},
                },
                "early": {
                    "class": "early",
                    "object_id": 4,
                    "data": {},
                },
            },
        }
        mapping = builder.renumber_objects_in_stream_order(graph)
        observed = [item["object_id"] for item in legacy_document.walk_objects(graph)]
        self.assertEqual(observed, [1, 2, 3])
        self.assertEqual(graph["data"]["late"]["data"]["target"], {"object_ref": 3})
        self.assertEqual(mapping, {1: 1, 9: 2, 4: 3})

    def test_transport_outputs_match_host_reference(self) -> None:
        self.assertEqual(builder.TRANSPORT_GRAPH_OUTPUTS, (1, 2, 9, 0))


class TransportPlaybackTests(unittest.TestCase):
    def test_host_grid_capture_and_rolling_playback(self) -> None:
        javac, java = shutil.which("javac"), shutil.which("java")
        if not javac or not java:
            self.skipTest("Java compiler and runtime are required for the frame simulation")
        source = (HALFTIME_DIR / "halftime.nitro").read_text(encoding="utf-8")
        # Exercise the actual DSP control flow with one channel and a synthetic host.
        source = source.replace("component halftime", "public class HalftimeProbe")
        source = re.sub(r"^   (?:audio|value)_(?:in|out)port (in|out);",
                        r"   double \1;", source, flags=re.M)
        source = re.sub(r"\b(?:audio|value)_(?:in|out)port ", "", source)
        source = re.sub(r"(?m)^   (f32<>|i64)\[(\w+)\] (\w+);",
                        r"   \1[] \3 = new \1[\2];", source)
        source = source.replace("f32<>", "f32").replace("const ", "static final ")
        source = re.sub(r"\b(reset|process)\n", r"void \1()\n", source)
        types = {"bool": "boolean", "f32": "double", "f64": "double",
                 "i32": "int", "i64": "long"}
        source = re.sub(r"\b(bool|f32|f64|i32|i64)(?=\[|\s+\w)",
                        lambda match: types[match[0]], source)
        probe = source.rsplit("}", 1)[0] + JAVA_PROBE + "}\n"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "HalftimeProbe.java"
            path.write_text(probe, encoding="utf-8")
            subprocess.run([javac, "--release", "17", str(path)], check=True, timeout=30)
            subprocess.run([java, "-cp", temporary, "HalftimeProbe"], check=True, timeout=30)


JAVA_PROBE = """
   static class EC { static final int samplerate = 1000; }
   enum IntWidth { I32 }
   enum LongWidth { I64 }
   enum RealWidth { F32, F64 }
   static final IntWidth i32 = IntWidth.I32;
   static final LongWidth i64 = LongWidth.I64;
   static final RealWidth f32 = RealWidth.F32, f64 = RealWidth.F64;
   static int cast(Number value, IntWidth type) { return value.intValue(); }
   static long cast(Number value, LongWidth type) { return value.longValue(); }
   static double cast(Number value, RealWidth type) { return value.doubleValue(); }
   static double fmax(double a, double b) { return Math.max(a, b); }
   static double fmin(double a, double b) { return Math.min(a, b); }
   static double floor(double a) { return Math.floor(a); }
   static double fabs(double a) { return Math.abs(a); }
   static double pow(double a, double b) { return Math.pow(a, b); }
   static double sin(double a) { return Math.sin(a); }
   static double cos(double a) { return Math.cos(a); }

   static void expect(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   void frame(double beat, double increment, double sample) {
      beat_time = beat;
      beat_per_frame = increment;
      in = sample;
      process();
   }

   static HalftimeProbe start(int pitch, int bars) {
      HalftimeProbe probe = new HalftimeProbe();
      probe.pitch = pitch;
      probe.bars = bars;
      probe.fade_ms = 20;
      probe.mix = 100;
      probe.transport_playing = true;
      return probe;
   }

   static void checkGrid(int pitch, int stretch, int bars, int meter, int framesPerBeat,
                         boolean arrangerRepeat) {
      HalftimeProbe probe = start(pitch, bars);
      int barFrames = meter * framesPerBeat;
      probe.bar_length = meter;
      int captureFrames = bars * barFrames;
      double increment = 1.0 / framesPerBeat;
      for (int frame = 0; frame < captureFrames * (1 + 3 * stretch); frame++) {
         int hostFrame = arrangerRepeat ? frame % barFrames : frame;
         double drum = frame % framesPerBeat == 0 ? 1 : 0;
         probe.frame(4096 - (4096 % meter) + hostFrame * increment, increment, drum);
         if (frame < captureFrames) {
            expect(!probe.has_playback && probe.out == drum, "capture must stay dry");
         } else {
            expect(probe.has_playback && probe.play_frames == captureFrames,
                   "recorded whole bars at frame " + frame);
            int pulseFrame = (frame - captureFrames) % (stretch * framesPerBeat);
            if (frame >= captureFrames + 20 && pulseFrame == 0)
               expect(probe.out > 0.999, "wet impulse on the grid at frame " + frame);
            if (pulseFrame == stretch * framesPerBeat / 2)
               expect(Math.abs(probe.out) < 0.001, "silence between wet impulses");
         }
      }
   }

   public static void main(String[] args) {
      checkGrid(-12, 2, 1, 4, 500, false);
      checkGrid(-24, 4, 2, 4, 447, false);
      checkGrid(-12, 2, 1, 3, 661, false);
      checkGrid(-12, 2, 1, 4, 500, true);

      HalftimeProbe fast = start(12, 1);
      for (int frame = 0; frame < 4000; frame++) {
         fast.frame(frame / 500.0, 0.002, frame % 500 == 0 ? 1 : 0);
         if (frame >= 2020 && frame % 250 == 0)
            expect(fast.out > 0.999, "double-speed wet impulse");
         if (frame >= 2000)
            expect(fast.has_playback, "fast playback must wrap a complete bank");
      }
      fast.frame(8, 0.002, 1);
      expect(fast.play_bank == 1, "switch when the next complete bar is ready");

      HalftimeProbe fractional = start(-12, 1);
      double beat = 8;
      double increment = 127.0 / 60_000.0;
      for (int frame = 0; frame < 10_000; frame++) {
         fractional.frame(beat, increment, 0.25);
         if (beat >= 12) {
            double expected = ((beat - 12) * 0.5) % 4;
            expect(Math.abs(fractional.play_phase - expected) < 1e-8,
                   "fractional frame boundaries must not accumulate loop drift");
         }
         beat += increment;
      }

      HalftimeProbe probe = start(-12, 1);
      for (int frame = 0; frame < 5500; frame++) {
         probe.frame(1.0 + frame / 500.0, 0.002, 0.25);
         expect(probe.has_playback == (frame >= 3500), "mid-bar start must wait");
      }
      double phase = probe.play_phase;
      probe.frame(probe.beat_time, 0.002, 0.25);
      expect(probe.play_phase == phase, "held Beat Time must hold playback phase");
      probe.frame(17, 0.002, 0.25);
      expect(!probe.has_playback && probe.out == 0.25, "off-grid seek must return dry");
      for (int frame = 0; frame <= 2400; frame++)
         probe.frame(20 + frame / 600.0, 1.0 / 600.0, 0.25);
      expect(probe.has_playback && probe.play_frames == 2400, "recapture at the new tempo");
      probe.mix = 0;
      probe.frame(24 + 1.0 / 600.0, 1.0 / 600.0, 0.73);
      expect(probe.out == 0.73, "Mix 0 must pass the input exactly");
      probe.transport_playing = false;
      probe.frame(probe.beat_time, 1.0 / 600.0, 0.51);
      expect(!probe.has_playback && probe.out == 0.51, "stop must return dry");
   }
"""


if __name__ == "__main__":
    unittest.main()
