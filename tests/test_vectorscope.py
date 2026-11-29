"""Verify Vectorscope's compiled signal path, history packing and SkSL trace."""

from functools import cache
import math
import runpy
import unittest

from grid_dsp_support import AVAILABLE, ROOT, grid_ir
from test_sonogram import Kernel


WORKSPACE = ROOT / "grid-modules/vectorscope"
SAMPLE_RATE = 44_100
WIDTH, HEIGHT = 12, 11


def point_word(x, y):
    return int(31 * x + 32.5) + 64 * int(31 * y + 32.5)


def unpack_words(outputs):
    words = [int(value) for vector in outputs for value in vector][:11]
    return [code for word in words for code in (word % 4096, word // 4096)]


def blur_rows(outputs):
    return [int(value) for vector in outputs for value in vector][:HEIGHT]


@unittest.skipUnless(AVAILABLE, "the DSP harness needs the local Windows 6.1.7 compiler profile")
class VectorscopeDSPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import llvmlite.binding as llvm

        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        target = llvm.Target.from_default_triple()
        cls.engines = []
        sources = [WORKSPACE / name for name in ("input.nitro", "trace.nitro", "blur.nitro")]
        for ir in grid_ir(*sources, sample_rate=SAMPLE_RATE):
            module = llvm.parse_assembly(ir)
            module.verify()
            engine = llvm.create_mcjit_compiler(module, target.create_target_machine())
            engine.finalize_object()
            cls.engines.append(engine)

    def test_xy_and_stereo_modes_preserve_thru_and_feed_the_same_axes_to_the_display(self):
        feeder = Kernel(self.engines[0], "VectorscopeInput", (8, 8, 8, 1), (8, 4, 4))
        feeder.inputs[0][:] = (.25, 1.125, .5, .375, .75, .125, -1.25, .25)
        feeder.inputs[1][:] = (-.625, 0., -.5, 0., -.25, 0., 1.5, 0.)
        feeder.inputs[2][:] = (.375, .875) * 4
        feeder.inputs[3][0] = 1.5
        feeder.step()
        self.assertEqual(tuple(feeder.outputs[0]), (.25, -.625, .5, -.5, .75, -.25, -1.25, 1.5))
        self.assertEqual(tuple(feeder.outputs[1]), (.25, -.625, .375, 0.))
        self.assertEqual(tuple(feeder.outputs[2]), (.25, -.625, .375, 1.5))
        feeder.events[0].value = True
        feeder.event_ports[0].count = 1
        feeder.step()
        self.assertEqual(tuple(feeder.outputs[0]), tuple(feeder.inputs[0]))
        self.assertEqual(tuple(feeder.outputs[1]), (.25, 1.125, .375, 0.))
        self.assertEqual(tuple(feeder.outputs[2]), (.25, 1.125, .375, 1.5))
        feeder.events[1].value = True
        feeder.event_ports[1].count = 1
        feeder.inputs[2][0] = 2.
        feeder.inputs[3][0] = 12.
        feeder.step()
        self.assertEqual(tuple(feeder.outputs[0]), tuple(feeder.inputs[0]))
        self.assertEqual(tuple(feeder.outputs[1]), (.25, 1.125, 3., 0.))
        self.assertEqual(tuple(feeder.outputs[2]), (.25, 1.125, 3., 10.))

    def test_ring_preserves_order_gives_the_requested_time_span_and_resets(self):
        trace = Kernel(self.engines[1], "VectorscopeTrace", (4, 1), (4, 4, 4))
        trace.inputs[1][0] = .008
        interval = round(.008 * SAMPLE_RATE / 21)
        expected = []
        for i in range(31):
            x, y = (i % 7 - 3) / 4, (i % 5 - 2) / 2
            trace.inputs[0][:] = (x, y, .75, 0.)
            trace.step()
            expected.insert(0, point_word(x, y))
            history = (expected + [0] * 22)[:22]
            self.assertEqual(unpack_words(trace.outputs), history)
            for _ in range(interval - 1):
                trace.inputs[0][:] = (1., 1., .5, 0.)
                trace.step()
                self.assertEqual(unpack_words(trace.outputs), history)
                self.assertEqual(trace.outputs[2][3], .5)
        trace.inputs[1][0] = .040
        trace.inputs[0][:] = (-2., 3., 2.5, 0.)
        trace.step()
        started = [point_word(-1., 1.), *([0] * 21)]
        self.assertEqual(unpack_words(trace.outputs), started)
        self.assertEqual(trace.outputs[2][3], 2.5)
        for _ in range(round(.040 * SAMPLE_RATE / 21) - 1):
            trace.inputs[0][:] = (0., 0., 0., 0.)
            trace.step()
        self.assertEqual(unpack_words(trace.outputs), started)
        self.assertEqual(trace.outputs[2][3], 0.)
        trace.step()
        self.assertEqual(unpack_words(trace.outputs)[:2], [point_word(0., 0.), started[0]])

    def test_motion_blur_overlays_old_and_new_positions_and_resets_when_disabled(self):
        blur = Kernel(self.engines[2], "VectorscopeBlur", (4,), (4, 4, 4))

        def run(x, y, seconds, frames):
            blur.inputs[0][:] = (x, y, .5, seconds)
            for _ in range(frames):
                blur.step()
            return blur_rows(blur.outputs)

        for x, y, row, column in ((-1., 1., 0, 0), (1., 1., 0, WIDTH - 1),
                                  (-1., -1., HEIGHT - 1, 0), (1., -1., HEIGHT - 1, WIDTH - 1)):
            run(0., 0., 0., 1)
            expected = [0] * HEIGHT
            expected[row] = 3 << (2 * column)
            self.assertEqual(run(x, y, 10., SAMPLE_RATE // 20), expected)

        for seconds in (.03, 1.5):
            run(0., 0., 0., 1)
            initial = run(-1., 0., seconds, SAMPLE_RATE // 10)[5]
            self.assertEqual(initial, 3)
            previous_and_new = run(1., 0., seconds, SAMPLE_RATE // 4)[5]
            self.assertEqual(previous_and_new >> (2 * (WIDTH - 1)), 3)
            self.assertEqual((previous_and_new & 3) > 0, seconds == 1.5)
            self.assertFalse(any(run(0., 0., 0., 1)))
            self.assertEqual(tuple(blur.outputs[2]), (0., 0., 0., 1.))

        center = run(0., 0., 2., SAMPLE_RATE // 20)
        self.assertEqual(center[5], 3 << 10 | 3 << 12)
        self.assertEqual(sum(bool(word) for word in center), 1)

    def test_long_blur_remains_visible_after_the_two_second_setting_fades(self):
        levels = []
        for seconds in (2., 10.):
            blur = Kernel(self.engines[2], "VectorscopeBlur", (4,), (4, 4, 4))
            blur.inputs[0][:] = (-1., 1., 0., seconds)
            for _ in range(SAMPLE_RATE // 10):
                blur.step()
            self.assertEqual(blur_rows(blur.outputs)[0] & 3, 3)
            blur.inputs[0][:] = (1., -1., 0., seconds)
            for _ in range(4 * SAMPLE_RATE):
                blur.step()
            levels.append(blur_rows(blur.outputs)[0] & 3)
        self.assertEqual(levels[0], 0)
        self.assertGreater(levels[1], 0)

    def test_blur_preserves_and_mixes_deposited_color_and_publishes_at_200_hz(self):
        blur = Kernel(self.engines[2], "VectorscopeBlur", (4,), (4, 4, 4))
        period = SAMPLE_RATE // 200

        def capture(x, y, hue, frames):
            blur.inputs[0][:] = (x, y, hue, 2.)
            for _ in range(frames):
                blur.step()
            return int(abs(blur.outputs[2][3])) - 1

        green = capture(-.97, .97, 0., period + 1)
        self.assertEqual(green & 63, 12)
        before_publish = capture(.97, -.97, 2 / 3, period - 1)
        self.assertEqual(before_publish, green)
        red_and_green = capture(.97, -.97, 2 / 3, 1)
        self.assertEqual(red_and_green & 63, 12)
        self.assertEqual(red_and_green >> 18, 3)
        mixed = capture(-.97, .97, 2 / 3, period)
        color = mixed & 63
        self.assertGreater(color & 3, 0)
        self.assertGreater((color >> 2) & 3, 0)
        self.assertEqual(color >> 4, 0)


class VectorscopeLayoutTests(unittest.TestCase):
    def test_inspector_knobs_and_left_aligned_labels_share_compact_rows(self):
        from device_preview import GRID, field, panel_items
        from project_contracts import help_strings

        build = runpy.run_path(str(WORKSPACE / "build.py"))
        controls = [{}, {}, {}, {}]
        ids = {id(item): index for index, item in enumerate(controls, 1)}
        panel = build["inspector_panel"](ids, *controls, help_strings(WORKSPACE / "live-help.properties"))
        items = list(panel_items(field(panel, 6212), {}, 39 * GRID, 38 * GRID))
        knobs = [(x + w, y, h) for item, x, y, w, h in items if item["class_id"] == 1687]
        labels = [(x, y, h, field(item, 6400)) for item, x, y, _, h in items if item["class_id"] == 1683]
        self.assertEqual(knobs, [(10 * GRID, GRID, 8 * GRID), (10 * GRID, 10 * GRID, 8 * GRID)])
        self.assertEqual(labels, [(x + GRID, y, h, 0) for x, y, h in knobs])

    def test_one_row_header_and_drawings_keep_their_layout_when_resized(self):
        from device_preview import GRID, field, panel_items
        from project_contracts import help_strings

        build = runpy.run_path(str(WORKSPACE / "build.py"))
        jacks = [{}, {}, {}, {}]
        drawings = [{}, {}]
        ids = {id(item): index for index, item in enumerate(jacks + drawings, 1)}
        panel = build["main_panel"]("Vectorscope", ids, jacks, drawings, help_strings(WORKSPACE / "live-help.properties"))
        self.assertTrue(field(panel, 10404) and field(panel, 10405))
        root = field(panel, 6212)
        for width, height in ((53, 35), (71, 53), (107, 71)):
            items = list(panel_items(root, {}, width * GRID, height * GRID))
            ports = {field(item, 6220): (x + w / 2, y, h)
                     for item, x, y, w, h in items if item["class_id"] == 2001}
            self.assertEqual(ports, {index: (x * GRID, GRID, 5 * GRID)
                                     for index, x in enumerate((2, 9, width - 11, width - 2), 1)})
            (x, w), = [(x, w) for item, x, _, w, _ in items if field(item, 6219) == "Vectorscope"]
            hue_x, = [x for item, x, _, _, _ in items if field(item, 6219) == "Hue"]
            self.assertGreaterEqual(w, 20 * GRID)
            self.assertGreaterEqual(hue_x - (x + w), GRID)
            layers = [(field(item, 6220), x, y, w, h) for item, x, y, w, h in items if item["class_id"] == 5517]
            self.assertEqual(layers, [(index, 0, 7 * GRID, width * GRID, (height - 7) * GRID) for index in (5, 6)])


@cache
def shader_effects():
    import skia

    header = "uniform float3 iResolution;\n"
    phosphor = (WORKSPACE / "phosphor.sksl").read_text(encoding="utf-8")
    trace = (WORKSPACE / "vectorscope.sksl").read_text(encoding="utf-8")
    return [skia.RuntimeEffect.MakeForShader(header + source) for source in (phosphor, trace)]


def render_trace(points, hue=0., *, width=204, height=144, blur_rows=(0,) * HEIGHT, stretch=False):
    import skia

    points = [point_word(x, y) for x, y in points]
    points.extend([0] * (22 - len(points)))
    appearance = hue + (2. if stretch else 0.)
    words = [a + 4096 * b for a, b in zip(points[::2], points[1::2], strict=True)] + [appearance]
    surface = skia.Surface(width, height)
    green = 1 + 12 * (1 + 64 + 4096 + 262144) if any(blur_rows) else 1
    blur_words = [*blur_rows, -green if stretch else green]
    for effect, data in zip(shader_effects(), [blur_words, words], strict=True):
        builder = skia.RuntimeShaderBuilder(effect)
        builder.setUniform("iResolution", [width, height, 1])
        for index, name in enumerate(("audioLow", "audioMedium", "audioHigh")):
            builder.setUniform(name, data[4 * index:4 * index + 4])
        surface.getCanvas().drawPaint(skia.Paint(Shader=builder.makeShader()))
    return surface.makeImageSnapshot()


def circle():
    return [(.75 * math.cos(i * math.tau / 21), .75 * math.sin(i * math.tau / 21)) for i in range(22)]


class VectorscopeShaderTests(unittest.TestCase):
    def test_circle_is_round_in_a_wide_panel_and_changes_color(self):
        import numpy as np
        import skia

        def pixels(points, hue=0.):
            return render_trace(points, hue).toarray(colorType=skia.ColorType.kRGBA_8888_ColorType).astype(int)

        empty = pixels([])
        green = pixels(circle()) - empty
        red = pixels(circle(), 2 / 3) - empty
        rows, cols = np.nonzero(green[:, :, 1] > 28)
        self.assertLessEqual(abs(np.ptp(rows) - np.ptp(cols)), 5)
        self.assertGreater(green[:, :, 1].max(), green[:, :, 0].max() + 80)
        self.assertGreater(red[:, :, 0].max(), red[:, :, 1].max() + 80)
        self.assertEqual(green[72, 102, :3].max(), 0)

        ramp = pixels([(i / 14 - .75, 0.) for i in range(22)]) - empty
        self.assertGreater(ramp[72, 63:75, 1].max(), ramp[72, 130:142, 1].max() + 75)

    def test_horizontal_and_vertical_inputs_draw_connected_segments(self):
        import numpy as np
        import skia

        for points, section in (([(-.8, 0.), (.8, 0.)], np.s_[72, 65:139]),
                                ([(0., -.8), (0., .8)], np.s_[35:109, 102])):
            image = render_trace(points).toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)
            self.assertGreater(image[section][:, 1].min(), 175)

    def test_blur_rows_interpolate_and_can_show_a_spot_away_from_the_trace(self):
        import skia

        points = [(0., -.55), (0., .55)]
        rows = [0] * HEIGHT
        rows[2] = 3 << 16 | 3 << 18 | 3 << 20
        color_type = skia.ColorType.kRGBA_8888_ColorType
        clean = render_trace(points).toarray(colorType=color_type).astype(int)
        blur = render_trace(points, blur_rows=rows).toarray(colorType=color_type).astype(int)
        change = blur - clean
        self.assertGreater(change[31, 146, 1], 80)
        self.assertEqual(change[108, 152, 1], 0)
        self.assertEqual(change[72, 102, 1], 0)
        self.assertTrue(0 < change[36, 146, 1] < change[31, 146, 1])

    def test_uniform_phosphor_stays_even_across_the_plot(self):
        import numpy as np
        import skia

        filled = (1 << (2 * WIDTH)) - 1
        image = render_trace([], blur_rows=[filled] * HEIGHT).toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)
        for channel in (image[26:118, 101, 1], image[72, 54:149, 1]):
            self.assertGreater(channel.min(), 125)
            self.assertLess(np.ptp(channel), 24)

    def test_axis_extremes_reach_the_square_and_stretched_corners(self):
        import skia

        color_type = skia.ColorType.kRGBA_8888_ColorType
        rows = [0] * HEIGHT
        rows[0] = 3 << (2 * (WIDTH - 1))
        for stretch, edge_x in ((False, 170), (True, 200)):
            background = render_trace([], stretch=stretch).toarray(colorType=color_type).astype(int)
            trace = render_trace([(1., 1.)], stretch=stretch).toarray(colorType=color_type).astype(int)
            blur = render_trace([], blur_rows=rows, stretch=stretch).toarray(colorType=color_type).astype(int)
            for image in (trace - background, blur - background):
                self.assertGreater(image[3:6, edge_x - 1:edge_x + 2, 1].max(), 80)
                self.assertEqual(image[30, edge_x - 30, 1], 0)
