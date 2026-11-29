"""Execute Spurlauf's production Nitro with a stereo source and independent heads."""
import ctypes
import math
import unittest

from grid_dsp_support import AVAILABLE, ROOT, grid_ir, Event, InputEventPort, aligned
from test_sonogram import Kernel, bind_external_calls


@unittest.skipUnless(AVAILABLE, "requires the pinned Windows 6.1.7 compiler")
class SpurlaufAudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = cls.compile_engine(44100, 1)

    @classmethod
    def compile_engine(cls, sample_rate, block_size):
        import llvmlite.binding as llvm
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        ir, = grid_ir(ROOT / "devices/spurlauf/spurlauf.nitro", sample_rate=sample_rate, block_size=block_size)
        cls.library = ctypes.CDLL("ucrtbase")
        symbols = {}
        for intrinsic, external in (("cos.f32", "cosf"), ("pow.f32", "powf"),
                                    ("floor.f32", "floorf"), ("floor.f64", "floor")):
            ir = ir.replace("@llvm." + intrinsic, "@" + external)
            symbols[external] = getattr(cls.library, external)
        module = llvm.parse_assembly(bind_external_calls(ir, symbols))
        module.verify()
        engine = llvm.create_mcjit_compiler(module, llvm.Target.from_default_triple().create_target_machine())
        engine.finalize_object()
        return engine

    def setUp(self):
        self.kernel = Kernel(self.engine, "Spurlauf", (2, *([1] * 28), 4), (2, 4, 4))
        self.kernel.events = (Event * 9)(*(Event(-2147483648, 0) for _ in range(9)))
        self.kernel.event_ports = aligned(InputEventPort * 9)
        for port, event in zip(self.kernel.event_ports, self.kernel.events):
            port.data, port.stride, port.count = ctypes.addressof(event), ctypes.sizeof(event), 1
        self.kernel.inputs[29][:] = [1000] * 4
        for i in range(4):
            self.head(i, 0, 100, 1, 25, 0, 0, 20)

    def head(self, index, *values):
        for port, value in zip(self.kernel.inputs[1 + index * 7:8 + index * 7], values, strict=True):
            port[0] = value

    def mode(self, mode):
        self.kernel.events[0].value = mode
        self.kernel.event_ports[0].count = 1

    def sample(self, left=0, right=0):
        self.kernel.inputs[0][:] = (left, right)
        self.kernel.step()
        return tuple(self.kernel.outputs[0])

    def test_empty_then_monitor_then_replace_and_replay(self):
        self.mode(2)
        self.assertEqual(self.sample(.5, -.25), (0, 0))
        self.mode(0)
        for _ in range(150):
            output = self.sample(.25, -.5)
        self.assertEqual(output, (.25, -.5))
        for source in ((.75, -.375), (-.25, .125)):
            self.mode(1)
            for _ in range(2048):
                self.sample(*source)
            self.mode(2)
            for _ in range(1900):
                output = self.sample()
            for actual, wanted in zip(output, source):
                self.assertAlmostEqual(actual, wanted, places=4)

    def test_four_independent_ranges_and_rates(self):
        self.mode(1)
        for i in range(4096):
            self.sample(i / 4096, -i / 8192)
        for i, rate in enumerate((1, -1, .5, 0)):
            self.head(i, i * 25, (i + 1) * 25, rate, 25, 0, 0, 20)
        self.mode(2)
        for _ in range(257):
            self.sample()
        words = [int(x) for x in self.kernel.outputs[1]]
        expected = (256, 1024 + 767, 2048 + 128, 3072)
        for word, loc in zip(words, expected, strict=True):
            self.assertEqual(word >> 16, math.floor(255 * loc / 4096))
        self.assertTrue(any(self.kernel.outputs[2]))

    def test_waveform_packets_preserve_a_short_impulse_and_tile_continuity(self):
        self.mode(1)
        for frame in range(4096):
            self.sample(1.0 if frame == 1041 else 0, 0)
        self.mode(2)
        packets = {}
        for _ in range(32):
            self.sample()
            address, *words = self.kernel.outputs[2]
            packets[int(address)] = [int(word) >> (4 * i) & 15 for word in words for i in range(6)]
        self.assertEqual(set(packets), set(range(32)))
        columns = [value for i in range(0, 32, 2) for value in packets[i][:16]]
        self.assertEqual([65], [i for i, level in enumerate(columns) if level == 15])
        for i in range(30):
            self.assertEqual(packets[i][16], packets[i + 2][0])

    def test_native_document_has_distinct_connected_waveform_tile_addresses(self):
        from devices.spurlauf import build
        from scripts import compiler_profiles, document_lints
        from grid_dsp_support import PROFILE
        import tempfile
        from pathlib import Path
        _, profile = compiler_profiles.validate_inputs(PROFILE)
        binaries = {}
        with tempfile.TemporaryDirectory() as folder:
            for source in build.PROJECT["sources"]["nitro"]:
                path = Path(folder) / (source + "bin")
                compiler_profiles.compile_source(build.HERE / source, path, PROFILE)
                binaries[source] = path.read_bytes()
        doc = build.document(binaries, profile)
        self.assertFalse(document_lints.lint_spurlauf_tile_addresses(doc))
        self.assertFalse(document_lints.lint_spurlauf_compact_layout(doc))
        objects = list(build.graph.iter_owned_objects(doc["body"]))
        import os
        import subprocess
        plots = [o for o in objects if o["class_id"] == 1804]
        self.assertEqual(8, len(plots))
        panels = [o for o in objects if o["class_id"] == 1680]
        main_items = panels[0]["fields"]["root_item#6212"]["value"]["fields"]["items#6221"]["value"]
        def model_name(item):
            model = objects[item["fields"]["data_model#6220"]["value"] - 1]
            return model["fields"]["preset_identifier#701"]["value"]

        main_knobs = [entry["Object"] for index, entry in enumerate(main_items[:-1])
                      if entry["Object"]["class_id"] == 1685 and main_items[index + 1]["Object"]["class_id"] == 5517
                      and model_name(main_items[index + 1]["Object"]).startswith("DIAL_")]
        self.assertEqual(12, len(main_knobs))
        for position, knob in enumerate(main_knobs):
            fields = knob["fields"]
            bounds = fields["layout_settings#6226"]["value"]["fields"]
            self.assertFalse(fields["show_value_popup#10599"]["value"])
            self.assertFalse(fields["allow_jump#11134"]["value"])
            self.assertFalse(fields["is_horizontal#6244"]["value"])
            self.assertEqual(86 + 8 * (position % 3), bounds["x#6215"]["value"])
            self.assertEqual(18 + 6 * (position // 3), bounds["y#6216"]["value"])
            model = objects[fields["data_model#6220"]["value"] - 1]
            self.assertEqual(f'{"ABCD"[position // 3]}_{("LEVEL", "PAN", "PITCH")[position % 3]}',
                             model["fields"]["preset_identifier#701"]["value"])
        for position, head in enumerate("ABCD"):
            menus = [o for o in build.graph.iter_owned_objects(panels[0]) if o["class_id"] == 1714
                     and objects[o["fields"]["data_model#6220"]["value"] - 1]["fields"]
                     ["preset_identifier#701"]["value"] == f"{head}_DIRECTION"]
            self.assertEqual(1, len(menus))
            self.assertIn({"Object": menus[0]}, main_items)
            fields = menus[0]["fields"]
            self.assertEqual((7, 1), (fields["style#6266"]["value"], fields["label_style#6262"]["value"]))
            layout = menus[0]["fields"]["layout_settings#6226"]["value"]
            self.assertEqual(1694, layout["class_id"])
            bounds = layout["fields"]
            self.assertEqual((76, 18 + 6 * position, 8),
                             tuple(bounds[key]["value"] for key in ("x#6215", "y#6216", "width#6217")))
        main_expressions = panels[0]["fields"]["expressions#6277"]["value"]
        for entry in main_expressions:
            fields = entry["Object"]["fields"]
            if fields["attribute_id#6316"]["value"] != 6310:
                continue
            widget = objects[fields["panel_item#6275"]["value"] - 1]
            if widget["class_id"] == 1683:
                self.assertRegex(fields["expression#6274"]["value"], r"^[ABCD]_ENGINE==1$")
                continue
            model = objects[widget["fields"]["data_model#6220"]["value"] - 1]
            identifier = model["fields"]["preset_identifier#701"]["value"]
            head, control = identifier.split("_")
            condition = f"{head}_ENGINE==1" if control in ("SPEED", "STRETCH", "GRAIN") else f"HEAD=={'ABCD'.index(head)}"
            self.assertEqual(condition, fields["expression#6274"]["value"])
        scripts = [o["fields"][key]["value"] for o in objects if o["class_id"] in (1806, 1807)
                   for key in ("press_action#10779", "release_action#10888")]
        scripts.extend(o["fields"]["click_action#10185"]["value"] for o in objects if o["class_id"] == 3405)
        inputs, _ = compiler_profiles.validate_inputs(PROFILE)
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([inputs["javac"], "--release", "17", "-d", folder,
                            ROOT / "tools/host_compiler/PanelScriptProbe.java"], check=True, capture_output=True)
            result = subprocess.run([inputs["java"], "-cp", os.pathsep.join((folder, inputs["jar"], inputs["libs"])),
                                     "PanelScriptProbe"], input="\n".join(scripts), text=True,
                                    capture_output=True, check=True)
            self.assertEqual(["OK"] * len(scripts), result.stdout.splitlines())
        addresses = [o for o in objects if o["class_id"] == 289
                     and o["fields"]["preset_identifier#701"]["value"].startswith("WAVE_TILE_")]
        self.assertEqual(list(range(16)), [o["fields"]["value#712"]["value"] for o in addresses])
        addresses[7]["fields"]["value#712"]["value"] = 0
        self.assertEqual(["PANEL031", "PANEL031"],
                         [f.rule for f in document_lints.lint_spurlauf_tile_addresses(doc)])
        menu = next(entry["Object"] for entry in main_items if entry["Object"]["class_id"] == 1714
                    and model_name(entry["Object"]) == "A_DIRECTION")
        style = menu["fields"]["style#6266"]
        value_popup = main_knobs[0]["fields"]["show_value_popup#10599"]
        style["value"], value_popup["value"] = 0, True
        self.assertEqual(["PANEL032", "PANEL032"],
                         [f.rule for f in document_lints.lint_spurlauf_compact_layout(doc)])
        style["value"], value_popup["value"] = 7, False
        tile = next(entry["Object"] for entry in main_items if entry["Object"]["class_id"] == 5517
                    and model_name(entry["Object"]) == "MAIN_DISPLAY_15")
        width = tile["fields"]["layout_settings#6226"]["value"]["fields"]["width#6217"]
        width["value"] += 2
        main_knobs[0]["class_id"] = 1687
        face = next(entry["Object"] for entry in main_items if entry["Object"]["class_id"] == 5517
                    and model_name(entry["Object"]) == "DIRECTION_A_0")
        face["fields"]["layout_settings#6226"]["value"]["fields"]["width#6217"]["value"] += 1
        self.assertEqual(["PANEL032", "PANEL032", "PANEL032"],
                         [f.rule for f in document_lints.lint_spurlauf_compact_layout(doc)])

    def test_region_drag_preserves_length_and_clamps_at_sample_edges(self):
        import llvmlite.binding as llvm
        ir, = grid_ir(ROOT / "devices/spurlauf/region_controls.nitro", sample_rate=48000)
        module = llvm.parse_assembly(ir)
        module.verify()
        engine = llvm.create_mcjit_compiler(module, llvm.Target.from_default_triple().create_target_machine())
        engine.finalize_object()
        kernel = Kernel(engine, "SpurlaufRegionControls", (1, 1, 1), (1, 1))
        for start, end, move, expected in (
                (20, 70, 10, (30, 80)), (20, 70, 100, (50, 100)),
                (20, 70, -100, (0, 50)), (0, 100, 50, (0, 100)),
                (20, 70, 0, (20, 70))):
            for port, value in zip(kernel.inputs, (start, end, move)):
                port[0] = value
            kernel.step()
            self.assertEqual(expected, tuple(port[0] for port in kernel.outputs))

    def test_frozen_grains_keep_playing_inside_short_region(self):
        self.mode(1)
        for i in range(2048):
            self.sample(math.sin(i * .08), -math.sin(i * .08))
        for i in range(4):
            self.kernel.events[2 + 2*i].value = 1
            self.kernel.event_ports[2 + 2*i].count = 1
            self.head(i, 20, 21, 0, 25, -3, 8, 5)
        self.mode(2)
        signal = [self.sample() for _ in range(1700)][600:]
        self.assertGreater(max(a for a, _ in signal) - min(a for a, _ in signal), .2)
        self.assertTrue(all(abs(a+b) < .00001 and abs(a) <= 1 for a, b in signal))

    def test_pan_and_combined_fade_apply_to_each_head(self):
        self.mode(1)
        for _ in range(2000):
            self.sample(.5, .5)
        for h in range(4):
            self.head(h, 0, 100, 0, 100 if h == 0 else 0, 0, 0, 20)
        self.kernel.inputs[29][0] = 0
        self.mode(2)
        for _ in range(2200):
            output = self.sample()
        self.assertAlmostEqual(output[0], .5, places=4)
        self.assertEqual(output[1], 0)
        self.mode(0)
        self.sample()
        self.kernel.inputs[29][0] = 2048 * 200
        self.mode(2)
        for _ in range(2200):
            output = self.sample()
        self.assertEqual(output, (0, 0))
        self.head(0, 0, 100, 1, 100, 0, 0, 20)
        signal = [self.sample()[0] for _ in range(7000)]
        self.assertGreater(max(signal), .49)
        self.assertLess(min(signal[3000:]), .001)

    def test_reverse_and_pingpong_cursor_reflect_at_both_ends(self):
        self.mode(1)
        for i in range(1024):
            self.sample(i / 1024, -i / 1024)
        for h in range(4):
            self.head(h, 0, 100, 1, 25, 0, 0, 20)
        self.kernel.events[1].value = 1
        self.kernel.events[3].value = 2
        self.kernel.event_ports[1].count = 1
        self.kernel.event_ports[3].count = 1
        self.mode(2)
        cursor = []
        for frame in range(2600):
            self.sample()
            if frame in (0, 1000, 1100, 2000, 2200):
                cursor.append(tuple(int(x) >> 16 for x in self.kernel.outputs[1][:2]))
        self.assertGreater(cursor[0][0], 250)
        self.assertLess(cursor[1][0], 10)
        self.assertGreater(cursor[1][1], 240)
        self.assertLess(cursor[2][1], cursor[1][1])
        self.assertLess(cursor[3][1], 20)
        self.assertGreater(cursor[4][1], cursor[3][1])

    def test_tape_switch_bypasses_stretch_per_head(self):
        self.mode(1)
        for i in range(2048):
            self.sample(i / 2048, -i / 2048)
        for h in range(4):
            self.head(h, 0, 100, 1, 25, 0, 8, 20)
        self.kernel.events[4].value = 1  # B Grain, A remains Tape.
        self.kernel.event_ports[4].count = 1
        self.mode(2)
        for _ in range(801):
            self.sample()
        a, b = [int(x) >> 16 for x in self.kernel.outputs[1][:2]]
        self.assertEqual(a, int(255 * 800 / 2048))
        self.assertEqual(b, int(255 * 100 / 2048))

    def test_full_take_keeps_earliest_audio_and_monitors_overflow_at_48khz(self):
        block = 1024
        engine = self.compile_engine(48000, block)
        kernel = Kernel(engine, "Spurlauf", (2 * block, *([block] * 28), 4 * block),
                        (2 * block, 4 * block, 4 * block))
        kernel.events = (Event * 9)(*(Event(-2147483648, 0) for _ in range(9)))
        kernel.event_ports = aligned(InputEventPort * 9)
        for port, event in zip(kernel.event_ports, kernel.events):
            port.data, port.stride, port.count = ctypes.addressof(event), ctypes.sizeof(event), 1
        kernel.inputs[29][:] = [1000] * (4 * block)
        kernel.input_flags = 0
        for head in range(4):
            for index, value in enumerate((0, 100, 1, 25, 0, 0, 40)):
                kernel.inputs[1 + 7 * head + index][:] = [value] * block
        kernel.events[0].value = 1
        kernel.event_ports[0].count = 1
        kernel.inputs[0][:] = [.75, -.25] * block
        for _ in range(16 * 48000 // block):
            kernel.step()
        kernel.inputs[0][:] = [-.5, .25] * block
        for _ in range(4):
            kernel.step()
        self.assertEqual(tuple(kernel.outputs[0][-2:]), (-.5, .25))
        kernel.events[0].value = 2
        kernel.event_ports[0].count = 1
        for _ in range(2):
            kernel.step()
        self.assertAlmostEqual(kernel.outputs[0][-2], .75, places=4)
        self.assertAlmostEqual(kernel.outputs[0][-1], -.25, places=4)


if __name__ == "__main__":
    unittest.main()
