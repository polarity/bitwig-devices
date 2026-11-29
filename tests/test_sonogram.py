"""Exercise Sonogram's exact compiler output and packed shader history."""

import ctypes as c
import math
import re
import runpy
import unittest

from grid_dsp_support import AVAILABLE, ROOT, Event, InputEventPort, aligned, grid_ir


WORKSPACE = ROOT / "grid-modules/sonogram"
SAMPLE_RATE = 44_100
GRID_RATE = SAMPLE_RATE * 4
BANDS = 32
COLUMNS = 48
TILES = 8
SECTIONS = 2
PAIRS_PER_BANK = TILES // 4


class Kernel:
    """Single engine frame through one generated Nitro component."""

    def __init__(self, engine, name, input_widths, output_widths):
        def entry(suffix, result, *arguments):
            address = engine.get_function_address(f"__NC{name}_{suffix}")
            if not address:
                raise ValueError(f"Missing {name} {suffix}")
            return c.CFUNCTYPE(result, *arguments)(address)

        pointer = c.c_void_p
        size = entry("sizeof", c.c_uint64)()
        self.state = aligned(c.c_uint8 * size)
        entry("ctor", None, pointer, pointer, pointer)(self.state, None, None)
        self.process = entry("process", c.c_int32, pointer, pointer, c.c_uint64,
                             pointer, pointer, pointer, pointer)
        self.inputs = [aligned(c.c_float * width) for width in input_widths]
        self.outputs = [aligned(c.c_float * width) for width in output_widths]
        self.input_pointers = aligned(pointer * len(self.inputs))
        self.input_pointers[:] = [c.addressof(vector) for vector in self.inputs]
        self.output_pointers = aligned(pointer * len(self.outputs))
        self.output_pointers[:] = [c.addressof(vector) for vector in self.outputs]
        self.input_flags = (1 << len(self.inputs)) - 1
        self.output_flags = aligned(c.c_uint64)
        self.events = (Event * 2)(Event(-2147483648, 0), Event(-2147483648, 0))
        self.event_ports = aligned(InputEventPort * len(self.events))
        for port, event in zip(self.event_ports, self.events, strict=True):
            port.data, port.stride = c.addressof(event), c.sizeof(event)

    def resolution(self, detailed):
        self.events[0].value = detailed
        self.event_ports[0].count = 1

    def reassignment(self, enabled):
        self.events[1].value = enabled
        self.event_ports[1].count = 1

    def step(self):
        self.process(self.state, self.input_pointers, self.input_flags, self.output_pointers,
                     c.byref(self.output_flags), self.event_ports, None)
        for port in self.event_ports:
            port.count = 0


def single_packets(paired):
    result = []
    for packet in paired:
        packed = int(abs(packet)) - 1
        sign = -1 if packet < 0 else 1
        result.extend((sign * (1 + packed % 4096), sign * (1 + packed // 4096)))
    return result


def bands(packets):
    return [((int(abs(packet)) - 1) >> (digit * 3)) & 7
            for packet in single_packets(packets) for digit in (3, 2, 1, 0)]


def band_for(hz):
    return int(BANDS * math.log(hz / 20, 1000))


def bind_external_calls(ir, symbols):
    """Use in-process addresses for Windows MCJIT's external calls."""
    def bind(match):
        result, name, arguments = match.groups()
        if name not in symbols:
            return match[0]
        address = c.cast(symbols[name], c.c_void_p).value
        output = "ret void" if result == "void" else f"ret {result} %result"
        assignment = "" if result == "void" else "%result = "
        return (f"define {result} @{name}({arguments}) {{\n"
                f"  {assignment}call {result} inttoptr (i64 {address} to ptr)({arguments})\n"
                f"  {output}\n}}")

    return re.sub(r"(?m)^declare (\w+) @([\w.]+)\(([^\n]*)\)$", bind, ir)


@unittest.skipUnless(AVAILABLE, "the DSP harness needs the local Windows 6.1.7 compiler profile")
class SonogramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import llvmlite.binding as llvm
        import numpy as np

        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        cls.math_library = c.CDLL("ucrtbase")
        math_intrinsics = ("sin", "cos", "exp", "log", "floor", "ceil")
        symbols = {f"{name}f": getattr(cls.math_library, f"{name}f") for name in math_intrinsics}
        cls.callbacks = []
        float_pointer = c.POINTER(c.c_float)
        fft_callback = c.CFUNCTYPE(None, float_pointer, float_pointer)
        window_callback = c.CFUNCTYPE(None, float_pointer, c.c_int32, c.c_bool)

        # Substitute the host external FFT/window primitives. All Grid DSP,
        # buffer management, cadence and packet encoding run as emitted LLVM.
        for size in (2048, 8192):
            def forward(source, target, size=size):
                spectrum = np.fft.rfft(np.ctypeslib.as_array(source, shape=(size,)))
                data = np.ctypeslib.as_array(target, shape=(size,))
                data[::2] = spectrum.real[:-1]
                data[1::2] = spectrum.imag[:-1]

            def window(target, kind, is_sqrt, size=size):
                shape = np.hanning(size + 1)[:-1]
                np.ctypeslib.as_array(target, shape=(size,))[:] = np.sqrt(shape) if is_sqrt else shape

            for name, callback in ((f"nitro_fft_forward_{size}", fft_callback(forward)),
                                   (f"nitro_window_fill_buffer_{size}", window_callback(window))):
                cls.callbacks.append(callback)
                symbols[name] = callback
        target = llvm.Target.from_default_triple()
        cls.engines = []
        sources = [WORKSPACE / name for name in
                   ("sonogram.nitro", "history.nitro", "split.nitro", "time_delay.nitro", "split_pair.nitro")]
        for ir in grid_ir(*sources, sample_rate=SAMPLE_RATE):
            # COFF MCJIT needs explicit relocations for scalar math calls that
            # LLVM otherwise introduces only while lowering the intrinsics.
            for intrinsic in math_intrinsics:
                ir = ir.replace(f"@llvm.{intrinsic}.f32", f"@{intrinsic}f")
            module = llvm.parse_assembly(bind_external_calls(ir, symbols))
            module.verify()
            engine = llvm.create_mcjit_compiler(module, target.create_target_machine())
            engine.finalize_object()
            cls.engines.append(engine)

    def analyzer(self, seconds=0.75, *, detailed=True, reassigned=False):
        analyzer = Kernel(self.engines[0], "Sonogram", (8, 1), (8, 4, 4))
        analyzer.inputs[1][0] = seconds
        analyzer.resolution(detailed)
        analyzer.reassignment(reassigned)
        return analyzer

    def signal(self, analyzer, frames, left=0.0, right=0.0, *, right_sign=1.0, bursts=None):
        previous = 0
        packets = []
        for frame in range(frames):
            # Four complete stereo Grid samples feed one engine frame.
            samples = []
            active = bursts is None or any(start <= frame < end for start, end in bursts)
            for subframe in range(4):
                t = (frame * 4 + subframe) / GRID_RATE
                samples.extend((0.75 * math.sin(math.tau * left * t) if active else 0.0,
                                right_sign * 0.75 * math.sin(math.tau * right * t) if active else 0.0))
            analyzer.inputs[0][:] = samples
            analyzer.step()
            self.assertEqual(tuple(analyzer.outputs[0]), tuple(analyzer.inputs[0]))
            row = tuple(analyzer.outputs[1][:PAIRS_PER_BANK]) + tuple(analyzer.outputs[2][:PAIRS_PER_BANK])
            sign = (row[0] > 0) - (row[0] < 0)
            if sign and sign != previous:
                packets.append((frame, row))
            previous = sign
        return packets

    def test_stereo_and_high_frequency_bands(self):
        analyzer = self.analyzer()
        packets = self.signal(analyzer, SAMPLE_RATE // 3, 110, 13_000)
        self.assertGreaterEqual(len(packets), 4)
        _, chunk = packets[-1]
        levels = bands(chunk)
        for frequency in (110, 13_000):
            expected = band_for(frequency)
            self.assertGreaterEqual(levels[expected], 6, levels)
        self.assertLess(levels[20], 4)

    def test_opposite_phase_does_not_cancel(self):
        analyzer = self.analyzer(detailed=False)
        packets = self.signal(analyzer, SAMPLE_RATE // 6, 1000, 1000, right_sign=-1)
        self.assertGreaterEqual(bands(packets[-1][1])[band_for(1000)], 6)

    def test_time_window_cadence_and_resolution_change(self):
        analyzer = self.analyzer(detailed=False)
        fast = self.signal(analyzer, SAMPLE_RATE // 5, 1000)
        self.assertGreaterEqual(len(fast), 4)
        self.assertEqual({b[0] - a[0] for a, b in zip(fast, fast[1:])}, {round(.75 * SAMPLE_RATE / COLUMNS)})
        analyzer.inputs[1][0] = 2
        analyzer.step()
        self.assertEqual(tuple(analyzer.outputs[1]), (0.0,) * 4)
        slow = self.signal(analyzer, SAMPLE_RATE // 4, 1000)
        self.assertGreaterEqual(len(slow), 2)
        self.assertEqual(slow[1][0] - slow[0][0], round(2 * SAMPLE_RATE / COLUMNS))
        analyzer.resolution(True)
        analyzer.step()
        self.assertEqual(tuple(analyzer.outputs[1]), (0.0,) * 4)
        self.assertFalse(self.signal(analyzer, 2048, 1000))
        detailed = self.signal(analyzer, 4000, 1000)
        self.assertGreaterEqual(bands(detailed[-1][1])[band_for(1000)], 6)

    def test_scalar_packet_keeps_24_columns_and_resets(self):
        history = Kernel(self.engines[1], "SonogramHistory", (1,), (4, 4, 4))
        recent = []
        for column in range(28):
            level = column % 8
            recent.insert(0, level)
            sign = -1 if column % 2 == 0 else 1
            history.inputs[0][0] = sign * (1 + level * 512)
            history.step()
            history.step()  # The same column may persist for thousands of samples.
        words = [int(value) for vector in history.outputs for value in vector]
        decoded = [(words[age // 8] >> ((age % 8) * 3)) & 7 for age in range(24)]
        self.assertEqual(decoded, recent[:24])
        self.assertEqual(words[3:], [0] * 9)
        history.inputs[0][0] = 0
        history.step()
        self.assertEqual([value for vector in history.outputs for value in vector], [0] * 12)

    def test_reported_tones_use_their_own_frequency_tiles(self):
        splitters = [Kernel(self.engines[2], "SonogramSplit", (4,), (1,) * PAIRS_PER_BANK) for _ in range(2)]
        pairs = [Kernel(self.engines[4], "SonogramSplitPair", (1,), (1, 1)) for _ in range(2 * PAIRS_PER_BANK)]
        histories = [Kernel(self.engines[1], "SonogramHistory", (1,), (4, 4, 4)) for _ in range(TILES)]
        for hz in (100, 270, 1000, 1800, 13000):
            columns = self.signal(self.analyzer(), SAMPLE_RATE // 3, left=hz)
            _, packets = next((frame, row) for frame, row in columns if frame >= 8192 and row[0] < 0)
            levels = []
            expected_packets = single_packets(packets)
            for bank, splitter in enumerate(splitters):
                offset = PAIRS_PER_BANK * bank
                splitter.inputs[0][:] = (*packets[offset:offset + PAIRS_PER_BANK], 0, 0)
                splitter.step()
                for lane, output in enumerate(splitter.outputs):
                    pair = pairs[offset + lane]
                    pair.inputs[0][0] = output[0]
                    pair.step()
                    for side, tile_packet in enumerate(pair.outputs):
                        tile = 2 * (offset + lane) + side
                        self.assertEqual(tile_packet[0], expected_packets[tile])
                        history = histories[tile]
                        history.inputs[0][0] = 0
                        history.step()
                        history.inputs[0][0] = tile_packet[0]
                        history.step()
                        words = [int(value) for vector in history.outputs for value in vector]
                        levels.extend(words[index] & 7 for index in range(0, 12, 3))
            expected = band_for(hz)
            self.assertGreaterEqual(levels[expected], 6, (hz, levels))
            self.assertTrue(all(level < 4 for index, level in enumerate(levels)
                                if abs(index - expected) > 2), (hz, levels))

    def test_split_pair_preserves_extreme_levels_parity_and_reset(self):
        splitter = Kernel(self.engines[4], "SonogramSplitPair", (1,), (1, 1))
        for packet, expected in ((2 ** 24, (4096, 4096)), (-(4096 * 17 + 1), (-1, -18)),
                                 (4096, (4096, 1)), (0, (0, 0)), (-1, (-1, -1))):
            splitter.inputs[0][0] = packet
            splitter.step()
            self.assertEqual(tuple(port[0] for port in splitter.outputs), expected)

    def test_high_resolution_separates_two_short_bursts(self):
        analyzer = self.analyzer()
        columns = self.signal(analyzer, 22050, left=1000, bursts=((9000, 9450), (12300, 12750)))
        bright = [bands(row)[band_for(1000)] >= 4 for _, row in columns]
        self.assertEqual(sum(value and not previous for previous, value in zip([False, *bright], bright)), 2)

    def test_reassignment_sharpens_a_right_channel_tone_near_a_band_edge(self):
        first_fast_band = 11
        hz = 20 * 1000 ** (first_fast_band / BANDS) - 1
        conventional = self.signal(self.analyzer(), 13230, right=hz)
        reassigned = self.signal(self.analyzer(reassigned=True), 13230, right=hz)
        ordinary_levels = bands(conventional[-1][1])
        reassigned_levels = bands(reassigned[-1][1])
        self.assertGreaterEqual(ordinary_levels[first_fast_band], 6)
        self.assertEqual([index for index, level in enumerate(reassigned_levels) if level >= 4], [first_fast_band - 1])
        self.assertGreaterEqual(reassigned_levels[first_fast_band - 1], 6)

    def test_reassignment_moves_a_burst_into_its_original_time_column(self):
        start, end = 8800, 9000
        period = round(.75 * SAMPLE_RATE / COLUMNS)
        delay = 4095
        conventional = self.signal(self.analyzer(), 16000, left=1000, bursts=((start, end),))
        reassigned = self.signal(self.analyzer(reassigned=True), 16000, left=1000, bursts=((start, end),))
        band = band_for(1000)
        conventional_bright = [frame for frame, row in conventional if bands(row)[band] >= 4]
        reassigned_bright = [frame - delay for frame, row in reassigned if bands(row)[band] >= 4]
        self.assertGreater(len(conventional_bright), 1)
        self.assertEqual(len(reassigned_bright), 1)
        self.assertIn((start + end) // 2, range(reassigned_bright[0] - period + 1, reassigned_bright[0] + 1))

    def test_reassignment_mode_and_time_changes_clear_pending_power(self):
        analyzer = self.analyzer(reassigned=True)
        columns = self.signal(analyzer, 8500, left=1000, right=1000, right_sign=-1)
        self.assertGreaterEqual(bands(columns[-1][1])[band_for(1000)], 6)
        analyzer.inputs[1][0] = 2
        cleared = self.signal(analyzer, 8500)
        self.assertTrue(cleared)
        self.assertTrue(all(not any(bands(row)) for _, row in cleared))
        analyzer.reassignment(False)
        analyzer.step()
        self.assertEqual(tuple(analyzer.outputs[1]), (0.0,) * 4)

    def test_older_sections_are_delayed_in_24_column_steps_and_clear(self):
        delays = [Kernel(self.engines[3], "SonogramTimeDelay", (4,), (4,)) for _ in range(SECTIONS - 1)]
        frames = []
        for column in range(77):
            sign = -1 if column % 2 == 0 else 1
            frames.append(tuple(sign * (column + lane + 1) for lane in range(4)))
            packet = frames[-1]
            for section, delay in enumerate(delays, 1):
                delay.inputs[0][:] = packet
                delay.step()
                delay.step()
                packet = tuple(delay.outputs[0])
                age = 24 * section
                self.assertEqual(packet, frames[column - age] if column >= age else (0,) * 4)
        for packet in ((0,) * 4, frames[0]):
            for delay in delays:
                delay.inputs[0][:] = packet
                delay.step()
                packet = tuple(delay.outputs[0])
                self.assertEqual(packet, (0,) * 4)


class SonogramLayoutTests(unittest.TestCase):
    def test_header_centers_the_title_and_anchors_both_jacks_as_width_changes(self):
        from device_preview import GRID, field, panel_items
        from project_contracts import help_strings

        build = runpy.run_path(str(WORKSPACE / "build.py"))
        source, thru = {}, {}
        help_text = help_strings(WORKSPACE / "live-help.properties")
        main = build["main_panel"]("Sonogram", {id(source): 1, id(thru): 2}, source, thru, [], help_text)
        root = field(main, 6212)
        for width in (53 * GRID, 71 * GRID, 107 * GRID):
            items = [(item, x, w) for item, x, _, w, _ in panel_items(root, {}, width, 35 * GRID)]
            jacks = {field(item, 6220): x + w / 2 for item, x, w in items if item["class_id"] == 2001}
            self.assertEqual(jacks, {1: 4.5 * GRID, 2: width - 4.5 * GRID})
            (title, x, w), = [entry for entry in items if entry[0]["class_id"] == 1683]
            self.assertEqual(field(title, 6400), 1)
            self.assertEqual(x + w / 2, width / 2)


class SonogramShaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import skia

        source = (WORKSPACE / "sonogram.sksl").read_text(encoding="utf-8")
        cls.effects = [skia.RuntimeEffect.MakeForShader(
            f"uniform float3 iResolution;\nconst float TILE = {index % TILES}.0;\n"
            f"const int AGE_SECTION = {index // TILES};\n" + source
        ) for index in range(SECTIONS * TILES)]
        cls.skia = skia

    def render(self, width, height, words_for_tile):
        surface = self.skia.Surface(width, height)
        canvas = surface.getCanvas()
        for tile, effect in enumerate(self.effects):
            builder = self.skia.RuntimeShaderBuilder(effect)
            builder.setUniform("iResolution", [width, height, 1])
            for name, words in zip(("audioLow", "audioMedium", "audioHigh"), words_for_tile(tile), strict=True):
                builder.setUniform(name, words)
            canvas.drawPaint(self.skia.Paint(Shader=builder.makeShader()))
        return surface.makeImageSnapshot().toarray()

    def test_tiles_fill_the_plot_and_newest_column_is_on_the_right(self):
        def words(tile):
            # Bright newest column in the bottom tile and bright oldest column in the top.
            recent = [7, 0, 0, 0] if tile == 0 else [0] * 4
            oldest = [0, 0, 0, 7 * (8 ** 7)] if tile == SECTIONS * TILES - 1 else [0] * 4
            return recent, [0] * 4, oldest

        for width, height in ((212, 112), (375, 209)):
            image = self.render(width, height, words)
            self.assertTrue((image[:, :, 3] == 255).all())
            # The corner pixel centers lie within the clamped half-cells.
            top, bottom = 0, height - 1
            left, right = 0, width - 1
            self.assertGreater(sum(map(int, image[bottom, right, :3])), 400)
            self.assertGreater(sum(map(int, image[top, left, :3])), 400)
            self.assertLess(sum(map(int, image[top, right, :3])), 100)
            self.assertLess(sum(map(int, image[bottom, left, :3])), 100)

        image = self.render(384, 192, words)
        ramp = [sum(map(int, pixel[:3])) for pixel in image[-1, 373:380]]
        self.assertEqual(ramp, sorted(set(ramp)))

    def test_bilinear_colors_match_where_four_tiles_meet(self):
        import numpy as np

        width, height = 384, 192
        levels = (0, 2, 5, 7)

        def constant(level):
            packed = level * ((8 ** 8 - 1) // 7)
            return [[packed] * 4] * 3

        references = [self.render(width, height, lambda tile: constant(level)) for level in levels]
        blended = self.render(width, height, lambda tile: constant(levels[2 * (tile >= TILES) + (tile % TILES > 0)]))
        cell_width, cell_height = width // COLUMNS, height // BANDS
        time_seam, band_seam = width // 2, height - 4 * cell_height
        right, bottom = time_seam + cell_width // 2, band_seam + cell_height // 2
        for x in range(right - cell_width, right):
            for y in range(bottom - cell_height, bottom):
                older = (right - (x + .5)) / cell_width
                upper = (bottom - (y + .5)) / cell_height
                weights = ((1 - older) * (1 - upper), (1 - older) * upper, older * (1 - upper), older * upper)
                expected = sum(weight * image[y, x, :3] for weight, image in zip(weights, references, strict=True))
                np.testing.assert_allclose(blended[y, x, :3], expected, atol=3)

    def test_silence_shows_only_the_100_hz_and_1_khz_guides(self):
        import numpy as np

        height = 240
        image = self.render(144, height, lambda tile: [[0] * 4] * 3)
        brightness = image[:, :, :3].astype(int).sum(axis=2)
        self.assertLessEqual(np.ptp(brightness, axis=1).max(), 3)
        marked = np.flatnonzero(brightness.mean(axis=1) > brightness[0, 0] + 4) + .5
        expected = [height * (1 - math.log(hz / 20, 1000)) for hz in (100, 1000)]
        for position in expected:
            self.assertTrue(any(abs(marked - position) < .8))
        self.assertTrue(all(min(abs(y - position) for position in expected) < .8 for y in marked))
