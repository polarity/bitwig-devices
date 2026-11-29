"""Execute Audio Buffer's generated Nitro LLVM with an isolated sample harness."""
from __future__ import annotations

import ctypes as c
import math
import unittest

from grid_dsp_support import AVAILABLE, ROOT, Event, InputEventPort, aligned, grid_ir


WORKSPACE = ROOT / "grid-modules/audio-buffer"
SAMPLE_RATE = 44100
GRID_FRAMES = 4
STEREO_CHANNELS = 2
UNPATCHED_PHASE = -16777216.0


class Runtime:
    """One engine frame containing four stereo Grid frames per jack."""

    def __init__(self, engine, shared_state=None, *, block_size=1):
        def function(suffix, result, *types):
            address = engine.get_function_address(f"__NCAudioBuffer_{suffix}")
            if not address:
                raise ValueError(f"Generated Nitro lacks its {suffix} entry point")
            return c.CFUNCTYPE(result, *types)(address)

        pointer = c.c_void_p
        size = function("sizeof", c.c_uint64)()
        self.state = aligned(c.c_uint8 * size)
        self.state_bytes = size
        if shared_state is None and engine.get_function_address("__NCAudioBuffer_mono_sizeof"):
            shared_size = function("mono_sizeof", c.c_uint64)()
            shared_state = aligned(c.c_uint8 * shared_size)
            function("mono_ctor", None, pointer)(shared_state)
        self.shared_state = shared_state
        function("ctor", None, pointer, pointer, pointer)(self.state, self.shared_state, None)
        self.stop = function("stop", None, pointer)
        self.process = function("process", c.c_int32, pointer, pointer, c.c_uint64,
                                pointer, pointer, pointer, pointer)
        self.block_size = block_size
        self.output_guards = []

        def guarded_output(width):
            storage = aligned(c.c_float * (width + 16))
            storage[:] = [123456.0] * len(storage)
            self.output_guards.append((storage, width))
            return (c.c_float * width).from_buffer(storage, 8 * c.sizeof(c.c_float))

        width = block_size * GRID_FRAMES * STEREO_CHANNELS
        self.vectors = [aligned(c.c_float * width) for _ in range(5)] + [guarded_output(width)]
        self.start_values = aligned(c.c_float * block_size)
        self.end_values = aligned(c.c_float * block_size)
        self.start = c.c_float.from_buffer(self.start_values)
        self.end = c.c_float.from_buffer(self.end_values)
        self.start.value, self.end.value = 0, 1
        self.inputs = aligned(pointer * 7)
        self.inputs[:] = [c.addressof(item) for item in (*self.vectors[:5], self.start, self.end)]
        self.display_packet = guarded_output(block_size * 8)
        self.wave_display = (c.c_float * 4).from_buffer(self.display_packet)
        self.pattern_display = (c.c_float * 4).from_buffer(self.display_packet, 4 * c.sizeof(c.c_float))
        self.outputs = aligned(pointer * 2)
        self.outputs[:] = (c.addressof(self.vectors[-1]), c.addressof(self.display_packet))
        self.output_mask = aligned(c.c_uint64)
        self.loop_event = Event(-2147483648, 0)
        self.pitch_lock_event = Event(-2147483648, 0)
        self.cycle_capture_event = Event(-2147483648, 0)
        events = (self.loop_event, self.pitch_lock_event, self.cycle_capture_event)
        self.ports = aligned(InputEventPort * len(events))
        for port, event in zip(self.ports, events, strict=True):
            port.data, port.stride = c.addressof(event), c.sizeof(event)
        self.set_loop(False)
        self.set_pitch_lock(False)
        self.set_cycle_capture(False)

    def set_loop(self, enabled):
        self.loop_event.value, self.ports[0].count = enabled, 1

    def set_pitch_lock(self, enabled):
        self.pitch_lock_event.value, self.ports[1].count = enabled, 1

    def set_cycle_capture(self, enabled):
        self.cycle_capture_event.value, self.ports[2].count = enabled, 1

    def set_inputs(self, *, record=0, play=0, rate=1, phase=UNPATCHED_PHASE, left=0, right=0):
        self.vectors[0][:] = (left, right) * (GRID_FRAMES * self.block_size)
        for vector, value in zip(self.vectors[1:5], (record, play, rate, phase), strict=True):
            vector[:] = (value, 0) * (GRID_FRAMES * self.block_size)

    def step(self):
        self.start_values[:] = [self.start.value] * self.block_size
        self.end_values[:] = [self.end.value] * self.block_size
        self.process(self.state, self.inputs, 0, self.outputs, c.byref(self.output_mask),
                     self.ports, None)
        for port in self.ports:
            port.count = 0
        return self.vectors[-1][0], self.vectors[-1][1]

    def tick(self, **inputs):
        self.set_inputs(**inputs)
        return self.step()


@unittest.skipUnless(AVAILABLE, "the DSP harness needs the local Windows 6.1.7 compiler profile")
class AudioBufferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import llvmlite.binding as llvm
        except ImportError as error:
            raise unittest.SkipTest("the DSP harness needs llvmlite") from error
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        core = WORKSPACE / "audio_buffer.nitro"
        source, display = grid_ir(core, WORKSPACE / "display_packet.nitro", sample_rate=SAMPLE_RATE)
        polyphonic, = grid_ir(core, sample_rate=SAMPLE_RATE, polyphonic=True)
        poly_block, = grid_ir(core, sample_rate=SAMPLE_RATE, polyphonic=True, block_size=1024)

        def compile_engine(ir):
            module = llvm.parse_assembly(ir)
            module.verify()
            target = llvm.Target.from_default_triple().create_target_machine()
            engine = llvm.create_mcjit_compiler(module, target)
            engine.finalize_object()
            return engine

        cls.engine = compile_engine(source)
        cls.display_engine = compile_engine(display)
        cls.poly_engine = compile_engine(polyphonic)
        cls.poly_block_engine = compile_engine(poly_block)

    def assert_stereo(self, actual, left, right):
        self.assertAlmostEqual(left, actual[0], places=5)
        self.assertAlmostEqual(right, actual[1], places=5)

    def assert_output_guards(self, runtime):
        for storage, width in runtime.output_guards:
            self.assertEqual(list(storage[:8]), [123456.0] * 8)
            self.assertEqual(list(storage[width + 8:]), [123456.0] * 8)

    def test_polyphonic_1024_frame_blocks_write_all_lanes_within_output_bounds(self):
        writer = Runtime(self.poly_block_engine, block_size=1024)
        reader = Runtime(self.poly_block_engine, writer.shared_state, block_size=1024)
        for voice in (writer, reader):
            voice.vectors[-1][:] = [float("nan")] * len(voice.vectors[-1])
            voice.display_packet[:] = [float("nan")] * len(voice.display_packet)
            voice.tick()
            self.assertEqual(list(voice.vectors[-1]), [0.0] * len(voice.vectors[-1]))
            self.assertTrue(all(math.isfinite(value) for value in voice.display_packet))
            self.assert_output_guards(voice)

        # Eight distinct floats expose a missing Grid subframe or channel swap.
        frames = (0.125, -0.25, 0.25, -0.375, 0.375, -0.5, 0.5, -0.625)
        writer.set_inputs(record=1)
        writer.vectors[0][:] = frames * writer.block_size
        writer.step()
        writer.tick()
        reader.set_loop(True)
        reader.set_inputs(play=1)
        reader.step()
        reader.vectors[-1][:] = [float("nan")] * len(reader.vectors[-1])
        reader.display_packet[:] = [float("nan")] * len(reader.display_packet)
        reader.step()
        # The loop's 3 ms edge fades alter the boundary, so compare its interior.
        actual = list(reader.vectors[-1])
        self.assertEqual(actual[2048:6144], (list(frames) * reader.block_size)[2048:6144])
        self.assertTrue(all(math.isfinite(value) for value in actual))
        self.assertTrue(all(math.isfinite(value) for value in reader.display_packet))
        self.assert_output_guards(writer)
        self.assert_output_guards(reader)

    def test_mono_display_unpacks_selected_voice_without_changing_values(self):
        pointer = c.c_void_p
        address = self.display_engine.get_function_address("__NCAudioBufferDisplay_process")
        self.assertTrue(address)
        process = c.CFUNCTYPE(c.c_int32, pointer, pointer, c.c_uint64,
                              pointer, pointer, pointer, pointer)(address)
        values = (1.0, 2.0, 16777215.0, 8388608.0, -0.125, 0.5, 1.0, 0.75)
        packet = aligned(c.c_float * 8)
        packet[:] = values
        wave, pattern = aligned(c.c_float * 4), aligned(c.c_float * 4)
        inputs, outputs = aligned(pointer * 1), aligned(pointer * 2)
        inputs[0] = c.addressof(packet)
        outputs[:] = (c.addressof(wave), c.addressof(pattern))
        process(None, inputs, 1, outputs, c.byref(c.c_uint64()), None, None)
        self.assertEqual((*wave, *pattern), values)

    def test_polyphonic_voices_share_one_take_with_independent_playheads(self):
        first = Runtime(self.poly_engine)
        second = Runtime(self.poly_engine, first.shared_state)
        self.assertLess(first.state_bytes, 512)
        self.assertEqual(second.state_bytes, first.state_bytes)
        self.assertIs(second.shared_state, first.shared_state)
        self.assertGreater(c.sizeof(first.shared_state), 30 * SAMPLE_RATE * GRID_FRAMES * 8)
        self.assertLess(c.sizeof(first.shared_state), 42 * 1024 * 1024)
        for index in range(1_000):
            first.tick(record=1, left=index / 1_000, right=-index / 2_000)
            second.tick(record=1, left=-0.75, right=0.125)
        first.tick()
        second.tick()
        # Constructing a later voice cannot clear a recorded take.
        third = Runtime(self.poly_engine, first.shared_state)
        self.assert_stereo(Runtime(self.poly_engine).tick(play=1), 0.0, 0.0)
        first.set_inputs(play=1, phase=0.25)
        second.set_inputs(play=1, phase=0.75)
        third.set_inputs(play=1, rate=2)
        for _ in range(200):
            a, b, independent_rate = first.step(), second.step(), third.step()
        self.assert_stereo(a, 0.24975, -0.124875)
        self.assert_stereo(b, 0.74925, -0.374625)
        self.assert_stereo(independent_rate, 0.398, -0.199)

    def test_polyphonic_writer_stop_preserves_take_until_a_new_record_edge(self):
        writer = Runtime(self.poly_engine)
        successor = Runtime(self.poly_engine, writer.shared_state)
        for _ in range(200):
            writer.tick(record=1, left=0.25, right=-0.5)
            successor.tick(record=1, left=-0.75, right=0.125)
        writer.stop(writer.state)
        for _ in range(200):
            audio = successor.tick(record=1, play=1, phase=0.5, left=-0.75, right=0.125)
        self.assert_stereo(audio, 0.25, -0.5)
        successor.tick()
        for _ in range(200):
            successor.tick(record=1, left=-0.75, right=0.125)
        successor.tick()
        for _ in range(200):
            audio = writer.tick(play=1, phase=0.5)
        self.assert_stereo(audio, -0.75, 0.125)

    def test_polyphonic_cycle_capture_records_and_replays_a_dense_take(self):
        runtime = Runtime(self.poly_engine)
        reader = Runtime(self.poly_engine, runtime.shared_state)
        runtime.set_cycle_capture(True)
        for frame in range(65):
            phase = (frame % 32) / 32
            runtime.tick(record=1, phase=phase, left=phase, right=-phase)
        runtime.tick()
        for _ in range(200):
            audio = reader.tick(play=1, phase=0.375)
        self.assert_stereo(audio, 0.375, -0.375)

    def test_grid_writes_and_recovers_all_four_stereo_frames(self):
        runtime = Runtime(self.engine)
        output = runtime.vectors[-1]
        output[:] = [float("nan")] * len(output)
        runtime.tick()
        self.assertEqual(list(output), [0.0] * len(output))

        # Distinct values expose dropped frames, swapped channels or stride errors.
        frames = (0.125, -0.25, 0.25, -0.375, 0.375, -0.5, 0.5, -0.625)
        runtime.set_inputs(record=1)
        runtime.vectors[0][:] = frames
        for _ in range(400):
            runtime.step()
        runtime.tick()
        for _ in range(200):
            runtime.tick(play=1)
        self.assertEqual(tuple(output), frames)

    def test_waveform_marks_record_and_play_positions(self):
        runtime = Runtime(self.engine)
        runtime.start.value, runtime.end.value = 0.25, 0.75
        display_interval = SAMPLE_RATE // 30 + 1

        def read_display():
            levels = [((int(runtime.wave_display[i // 6]) >> (4 * (i % 6))) & 15) for i in range(16)]
            head_code = int(runtime.wave_display[2]) // 65536
            flags = int(runtime.wave_display[3])
            return levels, head_code, flags

        runtime.set_inputs(record=1, left=0.4, right=-0.4)
        for _ in range(SAMPLE_RATE * 3):
            runtime.step()
        _, head, flags = read_display()
        self.assertTrue(flags & 8388608)
        self.assertLessEqual(abs(head - 26), 1)

        runtime.set_inputs()
        for _ in range(display_interval):
            runtime.step()
        levels, head, flags = read_display()
        self.assertEqual(levels, [6] * 16)
        self.assertEqual(head, 0)
        self.assertEqual((flags % 128, flags // 128 % 128, flags // 16384), (32, 95, 30))

        # A patched constant zero seeks to Loop Start even with Rate set to zero.
        runtime.set_inputs(play=1, rate=0, phase=0)
        for _ in range(display_interval):
            audio = runtime.step()
        self.assert_stereo(audio, 0.4, -0.4)
        _, head, flags = read_display()
        self.assertFalse(flags & 8388608)
        self.assertLessEqual(abs(head - 65), 1)

        runtime.set_inputs(play=1, rate=0, phase=0.5)
        for _ in range(display_interval):
            runtime.step()
        self.assertLessEqual(abs(read_display()[1] - 128), 1)

    def test_pattern_morphs_smoothly_using_the_take_so_far(self):
        runtime = Runtime(self.engine)
        runtime.set_inputs(record=1, left=0.8, right=-0.4)
        runtime.step()
        first = runtime.pattern_display[3]
        runtime.step()
        self.assertGreater(first, 0)
        self.assertLess(first, runtime.pattern_display[3])
        self.assertLess(runtime.pattern_display[3], 0.001)

        # Art responds before the first tap on the fixed 30-second inset scale.
        for _ in range(SAMPLE_RATE // 40):
            runtime.step()
        self.assertGreater(runtime.pattern_display[3], 0.06)
        self.assertEqual(runtime.wave_display[0], 0)
        for _ in range(SAMPLE_RATE // 4 - SAMPLE_RATE // 40):
            runtime.step()
        self.assertAlmostEqual(runtime.pattern_display[3], 0.506, delta=0.002)

        runtime.tick()
        before = tuple(runtime.pattern_display)
        runtime.tick(record=1)
        self.assertLess(abs(runtime.pattern_display[3] - before[3]), 0.001)
        runtime.set_inputs(record=1)
        for _ in range(SAMPLE_RATE):
            runtime.step()
        self.assertLess(runtime.pattern_display[3], 0.02)

    def test_pattern_playback_motion_tracks_rate_and_freezes(self):
        runtime = Runtime(self.engine)
        runtime.set_inputs(record=1, left=0.5, right=-0.3)
        for _ in range(200):
            runtime.step()
        runtime.set_inputs()
        for _ in range(3 * SAMPLE_RATE):
            runtime.step()
        runtime.set_loop(True)

        def advance(**inputs):
            before = runtime.pattern_display[0]
            runtime.set_inputs(**inputs)
            for _ in range(SAMPLE_RATE // 4):
                runtime.step()
            return runtime.pattern_display[0] - before

        unit = 6.283185307179586 / (18 * 4)
        self.assertAlmostEqual(advance(play=1, rate=1), unit, delta=0.001)
        self.assertAlmostEqual(advance(play=1, rate=2), 2 * unit, delta=0.001)
        self.assertAlmostEqual(advance(play=1, rate=0, phase=0.5), 0, delta=0.001)
        self.assertAlmostEqual(advance(play=0, rate=4), 0, delta=0.001)

        runtime.set_loop(False)
        # At x1 the one-shot lasts exactly as many samples as were captured.
        self.assertAlmostEqual(advance(play=1), unit * 200 / (SAMPLE_RATE // 4), delta=0.001)
        self.assertAlmostEqual(advance(play=1), 0, delta=0.001)

    def test_shared_gate_captures_but_play_needs_its_own_rising_edge(self):
        runtime = Runtime(self.engine)
        for frame in range(1000):
            out = runtime.tick(record=1, play=1,
                               left=frame / 1000, right=-frame / 2000)
            self.assert_stereo(out, 0, 0)
        self.assert_stereo(runtime.tick(), 0, 0)

        # With Phase unpatched, playback advances at the internal rate.
        for frame in range(201):
            out = runtime.tick(play=1)
        self.assert_stereo(out, 0.2, -0.1)

        # Inverting the Record gate generates a fresh Play edge as capture ends.
        for frame in range(1000):
            runtime.tick(record=1, play=0, left=frame / 2000, right=-frame / 1000)
        for frame in range(201):
            out = runtime.tick(record=0, play=1)
        self.assert_stereo(out, 0.1, -0.2)

    def test_capture_retrigger_rate_loop_and_external_phase(self):
        runtime = Runtime(self.engine)
        self.assert_stereo(runtime.tick(play=1), 0, 0)
        for frame in range(2000):
            runtime.tick(record=1, left=frame / 2000, right=-frame / 4000)
        runtime.tick()
        for rate in (0.5, 1.0, 2.0):
            with self.subTest(rate=rate):
                for _ in range(201):
                    out = runtime.tick(play=1, rate=rate)
                self.assert_stereo(out, 0.1 * rate, -0.05 * rate)
                runtime.tick()
        runtime.start.value, runtime.end.value = 0.25, 0.75
        runtime.set_loop(True)
        for _ in range(1201):
            out = runtime.tick(play=1)
        self.assert_stereo(out, 0.35, -0.175)
        runtime.tick()
        runtime.set_loop(False)
        for _ in range(150):
            out = runtime.tick(play=1, rate=0, phase=0)
        self.assert_stereo(out, 0.25, -0.125)
        self.assert_stereo(runtime.tick(play=1, rate=4, phase=1), 1499 / 2000, -1499 / 4000)
        self.assert_stereo(runtime.tick(play=1, phase=0.5), 999.5 / 2000, -999.5 / 4000)
        runtime.start.value, runtime.end.value = 0.75, 0.25
        self.assert_stereo(runtime.tick(play=1, phase=1), 0.75, -0.375)
        runtime.tick(record=1, play=1, left=0.6, right=-0.25)
        for _ in range(150):
            out = runtime.tick(play=1)
        self.assert_stereo(out, 0, 0)
        runtime.tick()
        for _ in range(150):
            out = runtime.tick(play=1, phase=1)
        self.assert_stereo(out, 0.6, -0.25)

    def test_capture_stops_at_capacity_with_two_stored_lanes(self):
        runtime = Runtime(self.engine)
        capacity = SAMPLE_RATE * 30
        frames = capacity * GRID_FRAMES
        buffer_bytes = frames * STEREO_CHANNELS * c.sizeof(c.c_float)
        mask_bytes = c.sizeof(c.c_int32) * sum(
            ((frames - 1) >> shift) + 1 for shift in (5, 10, 15, 20, 25))
        self.assertLessEqual(buffer_bytes + mask_bytes, runtime.state_bytes)
        self.assertLessEqual(runtime.state_bytes, buffer_bytes + mask_bytes + 256)
        runtime.tick(record=1, left=0.75, right=-0.75)
        runtime.set_inputs(record=1, left=0.5, right=-0.5)
        for _ in range(capacity - 1):
            runtime.step()
        runtime.tick(record=1, left=0.9, right=0.9)
        runtime.tick()
        runtime.set_loop(False)
        for _ in range(150):
            out = runtime.tick(play=1, phase=0)
        self.assert_stereo(out, 0.75, -0.75)
        self.assert_stereo(runtime.tick(play=1, phase=1), 0.5, -0.5)

    def test_reverse_phase_capture_plays_forward_in_the_same_region(self):
        runtime = Runtime(self.engine)
        runtime.start.value, runtime.end.value = 0.25, 0.75
        steps = 16384
        for step in range(steps + 1):
            fraction = step / steps
            runtime.tick(record=1, phase=1 - fraction, left=fraction, right=-0.5 * fraction)
        runtime.tick()
        runtime.set_inputs(play=1, phase=0, rate=0)
        for _ in range(150):
            out = runtime.step()
        self.assert_stereo(out, 1, -0.5)
        for phase in (0.12345, 0.5, 0.81234, 1.0):
            with self.subTest(phase=phase):
                self.assert_stereo(runtime.tick(play=1, phase=phase, rate=0),
                                   1 - phase, -0.5 * (1 - phase))

    def test_transport_phase_preserves_stereo_over_a_bar(self):
        runtime = Runtime(self.engine)
        runtime.set_inputs(record=1, phase=0)
        bar_frames = 2 * SAMPLE_RATE * GRID_FRAMES  # Four beats at 120 BPM.

        def signal(frame, frequency):
            return 0.5 * math.sin(math.tau * frequency * frame / (SAMPLE_RATE * GRID_FRAMES))

        for start in range(0, bar_frames, GRID_FRAMES):
            for lane in range(GRID_FRAMES):
                frame = start + lane
                runtime.vectors[4][2 * lane] = frame / bar_frames
                runtime.vectors[0][2 * lane] = signal(frame, 220)
                runtime.vectors[0][2 * lane + 1] = signal(frame, 330)
            runtime.step()
        runtime.tick()
        runtime.set_inputs(play=1, phase=0, rate=0)
        for _ in range(150):
            runtime.step()
        for frame in (101, 4679, 85001, 172017, bar_frames - 1):
            with self.subTest(frame=frame):
                left, right = runtime.tick(play=1, phase=frame / bar_frames, rate=0)
                self.assertAlmostEqual(left, signal(frame, 220), delta=0.0005)
                self.assertAlmostEqual(right, signal(frame, 330), delta=0.0005)

    def test_keep_pitch_traverses_half_and_quarter_regions_at_source_speed(self):
        runtime = Runtime(self.engine)
        for frame in range(1000):
            runtime.tick(record=1, left=frame / 1000, right=-frame / 2000)
        runtime.tick()
        runtime.start.value, runtime.end.value = 0.25, 0.75
        runtime.set_inputs(play=1, phase=0.125)
        for _ in range(150):
            out = runtime.step()
        self.assert_stereo(out, 0.312, -0.156)
        runtime.set_pitch_lock(True)
        for phase, expected in ((0.125, 0.375), (0.25, 0.5), (0.5, 0.25), (0.625, 0.375)):
            with self.subTest(phase=phase):
                self.assert_stereo(runtime.tick(play=1, phase=phase), expected, -0.5 * expected)
        runtime.end.value = 0.5
        self.assert_stereo(runtime.tick(play=1, phase=0.125), 0.375, -0.1875)
        self.assert_stereo(runtime.tick(play=1, phase=0.25), 0.25, -0.125)
        runtime.end.value = 0.25
        self.assert_stereo(runtime.tick(play=1, phase=0.875), 0.25, -0.125)

    def test_keep_pitch_uses_the_region_at_the_start_of_phase_capture(self):
        runtime = Runtime(self.engine)
        runtime.start.value, runtime.end.value = 0.25, 0.75
        runtime.set_pitch_lock(True)
        steps = 16384
        for step in range(steps + 1):
            phase = step / steps
            runtime.tick(record=1, phase=phase, left=phase, right=-0.5 * phase)
        runtime.tick()
        runtime.set_inputs(play=1, phase=0.125)
        for _ in range(150):
            out = runtime.step()
        self.assert_stereo(out, 0.125, -0.0625)
        runtime.end.value = 0.5
        self.assert_stereo(runtime.tick(play=1, phase=0.125), 0.125, -0.0625)
        self.assert_stereo(runtime.tick(play=1, phase=0.5), 0, 0)

    def test_cycle_capture_records_one_dense_cycle_at_audio_or_bar_rate(self):
        for cycle_frames in (672, 2 * SAMPLE_RATE * GRID_FRAMES):
            with self.subTest(cycle_frames=cycle_frames):
                runtime = Runtime(self.engine)
                runtime.set_cycle_capture(True)
                runtime.set_inputs(record=1, phase=0)
                # Start with a partial cycle and put both wraps inside Grid blocks.
                for start in range(0, cycle_frames + 24, GRID_FRAMES):
                    for lane in range(GRID_FRAMES):
                        frame = start + lane - 13
                        phase = (frame % cycle_frames) / cycle_frames
                        runtime.vectors[4][2 * lane] = phase
                        left = 0.5 * math.sin(math.tau * phase) if 0 <= frame < cycle_frames else 0.9
                        runtime.vectors[0][2 * lane] = left
                        runtime.vectors[0][2 * lane + 1] = -0.5 * left
                    runtime.step()
                runtime.tick()
                runtime.set_inputs(play=1, phase=0)
                for _ in range(150):
                    runtime.step()
                for phase in (0, 0.125, 0.25, 0.75, 0.9375, 1):
                    left = 0.5 * math.sin(math.tau * phase)
                    self.assert_stereo(runtime.tick(play=1, phase=phase), left, -0.5 * left)

    def test_cycle_capture_waiting_and_interrupted_takes(self):
        runtime = Runtime(self.engine)
        runtime.set_inputs(record=1, left=0.5, right=-0.25)
        for _ in range(200):
            runtime.step()
        runtime.tick()
        runtime.set_cycle_capture(True)
        runtime.tick(record=1, left=1, right=1)
        runtime.tick(record=1, phase=0.25, left=1, right=1)
        for _ in range(150):
            out = runtime.tick(play=1, phase=0.5)
        self.assert_stereo(out, 0.5, -0.25)
        runtime.tick(record=1, phase=0.875)
        runtime.tick(record=1, phase=0.125, left=1, right=1)
        runtime.tick(record=1, phase=0.25, left=1, right=1)
        runtime.tick(record=1, left=1, right=1)
        runtime.tick()
        for _ in range(150):
            out = runtime.tick(play=1, phase=0.5)
        self.assert_stereo(out, 0, 0)

    def test_cycle_capture_accepts_a_gate_falling_on_the_closing_wrap(self):
        runtime = Runtime(self.engine)
        runtime.tick(phase=0.75)
        runtime.set_cycle_capture(True)
        runtime.tick(record=1, phase=0, left=0.25, right=-0.5)
        runtime.tick(record=1, phase=0.25, left=0.5, right=-0.75)
        runtime.tick(record=1, phase=0.5, left=0.75, right=-0.25)
        runtime.tick(record=1, phase=0.75, left=1, right=0)
        runtime.tick(play=1, phase=0)
        for _ in range(150):
            out = runtime.tick(play=1, phase=0)
        self.assert_stereo(out, 0.25, -0.5)
        self.assert_stereo(runtime.tick(play=1, phase=0.5), 0.75, -0.25)
        self.assert_stereo(runtime.tick(play=1, phase=0.984375), 0.4375, -0.375)

    def test_phase_wrap_interpolates_both_directions(self):
        runtime = Runtime(self.engine)
        last = 30 * SAMPLE_RATE * GRID_FRAMES - 1
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                high, low = (last - 15) / last, 16 / last
                start, end = (low, high) if reverse else (high, low)
                runtime.tick(record=1, phase=start, left=0, right=0)
                runtime.tick(record=1, phase=end, left=1, right=-0.5)
                runtime.tick()
                runtime.set_inputs(play=1, phase=0)
                for _ in range(150):
                    out = runtime.step()
                self.assert_stereo(out, 0.5, -0.25)
                fraction = 0.25 if reverse else 0.75
                self.assert_stereo(runtime.tick(play=1, phase=8 / last),
                                   fraction, -0.5 * fraction)
                self.assert_stereo(runtime.tick(play=1, phase=0.5), 0, 0)
                runtime.tick()

    def test_phase_jumps_and_new_takes_leave_unwritten_frames_silent(self):
        runtime = Runtime(self.engine)
        runtime.set_inputs(record=1, phase=0.25, left=0.25, right=-0.125)
        for _ in range(SAMPLE_RATE // 30 + 1):
            runtime.step()
        head = int(runtime.wave_display[2]) // 65536
        self.assertLessEqual(abs(head - 65), 1)
        runtime.tick(record=1, phase=1, left=0.75, right=-0.625)
        runtime.tick()
        runtime.set_inputs(play=1, phase=1)
        for _ in range(150):
            out = runtime.step()
        self.assert_stereo(out, 0.75, -0.625)
        self.assert_stereo(runtime.tick(play=1, phase=0.25), 0.25, -0.125)
        self.assert_stereo(runtime.tick(play=1, phase=0.5), 0, 0)

        runtime.tick(record=1, phase=0, left=0.5, right=-0.25)
        runtime.tick(record=1, left=1, right=1)
        runtime.tick()
        runtime.set_inputs(play=1, phase=0)
        for _ in range(150):
            out = runtime.step()
        self.assert_stereo(out, 0.5, -0.25)
        self.assert_stereo(runtime.tick(play=1, phase=0.25), 0, 0)
        self.assert_stereo(runtime.tick(play=1, phase=1), 0, 0)
