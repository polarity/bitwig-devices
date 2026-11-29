from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "modulators" / "gesture-loop" / "reference.py"
SPEC = importlib.util.spec_from_file_location("gesture_loop_reference", REFERENCE_PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
GestureLoopReference = MODULE.GestureLoopReference


class GestureLoopReferenceTests(unittest.TestCase):
    def test_empty_buffer_behaves_like_a_macro(self) -> None:
        model = GestureLoopReference(48_000)
        self.assertAlmostEqual(model.process(0.25), 0.25)
        self.assertEqual(model.recording_indicator, 0.0)

    def test_record_stop_trims_mouse_travel_before_and_after_the_gesture(self) -> None:
        model = GestureLoopReference(1_000)
        model.click_record(0.0)
        for _ in range(200):
            model.process(0.0)
        self.assertTrue(model.is_armed)
        self.assertEqual(model.record_frames, 0)
        captured = [model.process((frame + 1) / 1_000.0) for frame in range(1_000)]
        for _ in range(300):
            model.process(1.0)
        raw_frames = model.record_frames
        model.click_record(1.0)
        self.assertEqual(captured[-1], 1.0)
        self.assertEqual(raw_frames, 1_300)
        self.assertEqual(model.loop_frames, 1_011)
        self.assertEqual(model.point_count, 255)
        playback = [model.process(-1.0) for _ in range(model.loop_frames)]
        self.assertEqual(model.play_frame, 0)
        self.assertGreater(playback[500], playback[100])

    def test_arming_waits_for_first_motion_and_lights_the_indicator(self) -> None:
        model = GestureLoopReference(1_000)
        model.click_record(0.25)
        self.assertTrue(model.is_armed)
        self.assertFalse(model.is_recording)
        self.assertEqual(model.recording_indicator, 1.0)
        for _ in range(500):
            self.assertAlmostEqual(model.process(0.25), 0.25)
        self.assertEqual(model.record_frames, 0)
        self.assertEqual(model.point_count, 0)
        model.process(0.3)
        self.assertFalse(model.is_armed)
        self.assertTrue(model.is_recording)
        self.assertEqual(model.buffer, [0.25, 0.3])

    def test_second_record_click_cancels_an_armed_capture(self) -> None:
        model = GestureLoopReference(48_000)
        model.click_record(0.4)
        model.click_record(0.4)
        self.assertFalse(model.is_armed)
        self.assertFalse(model.is_recording)
        self.assertFalse(model.is_playing)
        self.assertEqual(model.recording_indicator, 0.0)
        self.assertAlmostEqual(model.process(0.7), 0.7)

    def test_new_recording_replaces_the_previous_loop(self) -> None:
        model = GestureLoopReference(1_000)
        model.click_record(0.2)
        for frame in range(100):
            model.process(0.2 + (frame + 1) / 1_000.0)
        model.click_record(0.3)
        self.assertTrue(model.is_playing)
        model.click_record(0.8)
        self.assertTrue(model.is_armed)
        self.assertFalse(model.is_recording)
        self.assertFalse(model.is_playing)
        self.assertEqual(model.buffer, [])
        model.process(0.9)
        self.assertTrue(model.is_recording)
        self.assertEqual(model.buffer, [0.8, 0.9])

    def test_clear_aborts_recording_and_restores_manual_mode(self) -> None:
        model = GestureLoopReference(48_000)
        model.click_record(0.1)
        model.process(0.2)
        model.clear()
        self.assertEqual(model.recording_indicator, 0.0)
        self.assertFalse(model.is_playing)
        self.assertEqual(model.point_count, 0)
        self.assertAlmostEqual(model.process(0.7), 0.7)

    def test_single_movement_creates_a_valid_short_loop(self) -> None:
        model = GestureLoopReference(48_000)
        model.click_record(0.42)
        model.process(0.43)
        model.click_record(0.43)
        self.assertTrue(model.is_playing)
        self.assertEqual(model.loop_frames, 1)
        self.assertAlmostEqual(model.process(0.0), 0.42)

    def test_sixty_second_limit_starts_playback(self) -> None:
        model = GestureLoopReference(1_000)
        model.click_record(0.0)
        for frame in range(60_000):
            model.process(((frame % 1_000) + 1) / 1_000.0)
        self.assertFalse(model.is_recording)
        self.assertTrue(model.is_playing)
        self.assertEqual(model.loop_frames, 60_000)
        self.assertEqual(model.point_count, 15_000)

    def test_capture_rate_is_samplerate_independent(self) -> None:
        for sample_rate in (44_100, 48_000, 96_000, 192_000):
            with self.subTest(sample_rate=sample_rate):
                model = GestureLoopReference(sample_rate)
                model.click_record(0.0)
                for frame in range(sample_rate):
                    model.process((frame + 1) / sample_rate)
                model.click_record(1.0)
                self.assertEqual(model.point_count, 251)
                self.assertAlmostEqual(model.loop_frames, sample_rate, delta=20)

    def test_trailing_idle_is_trimmed_but_an_internal_pause_is_kept(self) -> None:
        model = GestureLoopReference(1_000)
        model.click_record(0.0)
        for _ in range(100):
            model.process(0.0)
        for frame in range(100):
            model.process((frame + 1) * 0.005)
        for _ in range(200):
            model.process(0.5)
        for frame in range(100):
            model.process(0.5 + (frame + 1) * 0.005)
        for _ in range(300):
            model.process(1.0)
        raw_frames = model.record_frames
        raw_points = model.point_count
        model.click_record(1.0)
        self.assertEqual(raw_frames, 700)
        self.assertEqual(model.loop_frames, 411)
        self.assertEqual(model.point_count, 105)
        self.assertLess(model.loop_frames, raw_frames)
        self.assertLess(model.point_count, raw_points)
        self.assertGreater(model.loop_frames, 300)

    def test_crossfade_reduces_wrap_discontinuity(self) -> None:
        model = GestureLoopReference(1_000)
        model.buffer = [0.0, 1.0]
        model.point_count = 2
        model.loop_frames = 100
        model.play_frame = 90
        model.is_playing = True
        tail = [model.process(0.0) for _ in range(10)]
        first = model.process(0.0)
        self.assertLess(abs(tail[-1] - first), 0.2)


class GestureLoopContractTests(unittest.TestCase):
    def test_local_document_build_roundtrips_and_is_deterministic(self) -> None:
        parser = ROOT / "tools/document_codec/target/release" / (
            "bwmodule-parser.exe" if sys.platform == "win32" else "bwmodule-parser"
        )
        if not parser.is_file():
            self.skipTest("repository document codec has not been built")
        script = ROOT / "modulators/gesture-loop/build.py"
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            command = [sys.executable, str(script), "--out", directory]
            first = subprocess.run(command, check=True, capture_output=True, text=True)
            first_receipt = json.loads(first.stdout)
            self.assertFalse(first_receipt["hostVerified"])
            self.assertEqual(2, first_receipt["serializationFormat"])
            second = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(first_receipt["outputSha256"],
                             json.loads(second.stdout)["outputSha256"])

    def test_identity_and_public_contract_are_stable(self) -> None:
        directory = ROOT / "modulators" / "gesture-loop"
        project = json.loads((directory / "bitwig-project.json").read_text(encoding="utf-8"))
        graph = json.loads((directory / "graph.json").read_text(encoding="utf-8"))
        self.assertEqual("d86736dc-9b9d-56c4-a5fd-5cb05d371359", project["identity"]["uuid"])
        nitro = next(item for item in graph["components"] if item["id"] == "gesture-loop")
        self.assertEqual(
            [
                ("in", "audio", "control"),
                ("in", "event", "record"),
                ("in", "event", "clear"),
                ("in", "value", "restore"),
                ("out", "audio", "out"),
                ("out", "audio", "recording"),
                ("out", "event", "saved"),
            ],
            [(item["direction"], item["kind"], item["name"]) for item in nitro["ports"]],
        )
        self.assertEqual(
            ["macro", "record", "clear", "gesture-loop", "recording-state", "panel-state", "panel-drawing",
             "modulation-source"],
            graph["rootChildren"],
        )

    def test_visible_panel_items_do_not_overlap(self) -> None:
        panel = json.loads(
            (ROOT / "modulators" / "gesture-loop" / "panel.json").read_text(encoding="utf-8")
        )
        items = panel["items"]
        item_types = {item["id"]: item["type"] for item in items}
        self.assertEqual("mapping-source", item_types["mapping"])
        self.assertEqual("text-field", item_types["label"])
        for item in items:
            self.assertGreaterEqual(item["x"], 0)
            self.assertGreaterEqual(item["y"], 0)
            self.assertLessEqual(item["x"] + item["width"], panel["width"])
            self.assertLessEqual(item["y"] + item["height"], panel["height"])
        # The drawing covers its hit areas and carries the native knob and
        # toggle; the icon decorates the toggle.
        passive = {"image", "drawing-surface"}
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                if left["type"] in passive or right["type"] in passive:
                    continue
                separated = (
                    left["x"] + left["width"] <= right["x"]
                    or right["x"] + right["width"] <= left["x"]
                    or left["y"] + left["height"] <= right["y"]
                    or right["y"] + right["height"] <= left["y"]
                )
                self.assertTrue(separated, f"{left['id']} overlaps {right['id']}")

    def test_nitro_source_keeps_memory_and_timing_limits(self) -> None:
        source = (ROOT / "modulators" / "gesture-loop" / "gesture_loop.nitro").read_text(
            encoding="utf-8"
        )
        for marker in (
            "BUFFER_HZ = 250",
            "MAX_SAMPLES = 15000",
            "MAX_SECONDS = 60.0",
            "MOTION_EPSILON = 0.0001",
            "TRIM_TAIL_SECONDS = 0.010",
            "fmin(0.010 * EC.samplerate.f32",
            "event_inport void record",
            "event_inport void clear",
        ):
            self.assertIn(marker, source)

    def test_nitro_source_keeps_live_verified_jit_layout(self) -> None:
        source = (ROOT / "modulators" / "gesture-loop" / "gesture_loop.nitro").read_text(
            encoding="utf-8"
        )
        buffer_declaration = "f32[MAX_SAMPLES] buffer = zero_init;"
        self.assertIn("bool is_recording = false;", source)
        self.assertIn("bool is_armed = false;", source)
        self.assertIn("bool record_requested = false;", source)
        self.assertIn("(is_armed || is_recording)", source)
        self.assertIn(buffer_declaration, source)
        self.assertGreater(source.index(buffer_declaration), source.index("i32 start_index1 = 0;"))
        self.assertGreaterEqual(source.count("else if"), 4)


if __name__ == "__main__":
    unittest.main()
