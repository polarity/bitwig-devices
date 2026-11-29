import copy
from importlib.util import find_spec
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from bitwig_nitro import decompile_nitrobin
from bitwig_nitro.nitrobin_decompiler import AstNode

from devices.common import document_graph
from devices.filar import init_preset, panel_layout, reference, spectrum
from devices.filar.build import assemble_document
from scripts import device_preflight as preflight


HERE = Path(__file__).resolve().parents[1] / "devices/filar"


class FilarReferenceTests(unittest.TestCase):
    def test_harmonic_default_fixed_fundamental_and_ordered_extremes(self):
        self.assertEqual([reference.ratio(n) for n in range(1, 65)], list(range(1, 65)))
        for spread in (-3, 3):
            for bend in (-1, 1):
                frequencies = [reference.ratio(n, spread, bend) for n in range(1, 65)]
                self.assertEqual(frequencies[0], 1)
                self.assertTrue(all(a < b for a, b in zip(frequencies, frequencies[1:])))
        self.assertEqual(reference.ratio(2, -3), 1.125)
        self.assertEqual(reference.ratio(2, 3), 9.0)
        self.assertLess(reference.ratio(64, 3, 1), 2 ** panel_layout.SPECTRUM_OCTAVES)
        self.assertEqual(reference.ratio(2, 0.5, -1), reference.ratio(2, 0.5, 1))

    def test_rolloff_preserves_fundamental_and_scales_higher_partials(self):
        for amount in (0.0, 0.5, 1.0):
            self.assertEqual(reference.rolloff_gain(1, amount), 1.0)
        self.assertTrue(all(reference.rolloff_gain(n, 0.0) == 1.0 for n in range(1, 65)))
        self.assertAlmostEqual(reference.rolloff_gain(2, 0.5), 1 / math.sqrt(15))
        self.assertAlmostEqual(reference.rolloff_gain(3, 0.5), 1 / math.sqrt(21))
        gains = [reference.rolloff_gain(n, 0.5) for n in range(1, 65)]
        self.assertTrue(all(low > high for low, high in zip(gains, gains[1:])))
        self.assertLess(reference.rolloff_gain(2, 1.0), gains[1])
        for partial in (2, 8, 32, 64):
            full = 1 / (1 + reference.rolloff_weight(partial))
            self.assertAlmostEqual(reference.rolloff_gain(partial, 1), full)
            db = [20 * math.log10(reference.rolloff_gain(partial, n / 10)) for n in range(11)]
            for low, high in zip(db, db[1:]):
                self.assertAlmostEqual(high - low, db[-1] / 10)

    def test_tail_and_nyquist(self):
        self.assertEqual(reference.tail_level(33, 0), 0)
        self.assertAlmostEqual(reference.tail_level(64, 1), 0.03)
        self.assertGreater(reference.tail_level(33, 1), reference.tail_level(64, 1))
        for rate in (44100, 48000, 96000):
            self.assertAlmostEqual(reference.nyquist_gain(0.45 * rate, rate), 1)
            self.assertAlmostEqual(reference.nyquist_gain(0.47 * rate, rate), 0.5)
            self.assertAlmostEqual(reference.nyquist_gain(0.49 * rate, rate), 0)
            self.assertEqual(reference.nyquist_gain(rate, rate), 0)

    def test_envelopes(self):
        self.assertAlmostEqual(reference.held_envelope(0.002, 0.004, 0.05, 0.8), 0.5)
        self.assertEqual(reference.held_envelope(0.004, 0.004, 0.05, 0.8), 1)
        self.assertEqual(reference.held_envelope(1, 0.004, 0.05, 0.0), 0)
        self.assertEqual(reference.held_envelope(1, 0.004, 0.05, 0.8), 0.8)
        self.assertEqual(reference.partial_duration(0.05, 1.0), 0.05)
        self.assertEqual(reference.partial_duration(0.08, 0.0), 0.005)
        self.assertEqual(reference.partial_duration(0.08, 0.5), 0.02)
        self.assertEqual(reference.partial_duration(0.16, 0.5), 0.04)

    def test_partial_decay_duration_does_not_change_held_level(self):
        attack = reference.partial_duration(0.032, 0.5)
        fast = reference.partial_duration(0.16, 0.0)
        slow = reference.partial_duration(0.16, 1.0)
        self.assertAlmostEqual(reference.held_envelope(attack / 2, attack, fast, 0.6), 0.5)
        self.assertAlmostEqual(reference.held_envelope(attack + fast, attack, fast, 0.6), 0.6)
        self.assertGreater(reference.held_envelope(attack + fast, attack, slow, 0.6), 0.6)
        self.assertAlmostEqual(reference.held_envelope(attack + slow, attack, slow, 0.6), 0.6)

    def test_quarter_wave_approximation(self):
        error = max(abs(reference.sine(i / 4096) - math.sin(math.tau * i / 4096))
                    for i in range(4096))
        self.assertLess(error, 4e-6)


class FilarContractTests(unittest.TestCase):
    def build_device(self):
        project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        binaries = dict.fromkeys(project["sources"]["nitro"], b"")
        with patch("devices.filar.build.configure_core"):
            return assemble_document(project, binaries)

    def test_shader_revision_does_not_reuse_legacy_preset_key(self):
        project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        binaries = dict.fromkeys(project["sources"]["nitro"], b"")
        shader_path = HERE / project["sources"]["sksl"][0]
        original_read = Path.read_text

        def drawing_key(shader_suffix):
            def read_text(path, *args, **kwargs):
                source = original_read(path, *args, **kwargs)
                return source + shader_suffix if path == shader_path else source

            with patch("devices.filar.build.configure_core"), patch.object(Path, "read_text", read_text):
                document = assemble_document(project, binaries)
            atoms = document["body"]["fields"]["child_components#173"]["value"]
            drawing = next(atom["Object"] for atom in atoms if atom["Object"]["class_id"] == 5512)
            return drawing["fields"]["preset_identifier#701"]["value"]

        current = drawing_key("")
        self.assertNotEqual(current, "PANEL_DRAWING")
        self.assertEqual(current, drawing_key(""))
        self.assertNotEqual(current, drawing_key("\n// New shader revision\n"))

    def test_panel_uses_full_width_with_spectrum_legends(self):
        document = self.build_device()
        panels = document["body"]["fields"]["panels#6213"]["value"]
        panel = panels[0]["Object"]["fields"]
        self.assertEqual(panel["width#6232"]["value"], panel_layout.WIDTH)
        items = panel["root_item#6212"]["value"]["fields"]["items#6221"]["value"]
        labels = [entry["Object"]["fields"]["text#6219"]["value"] for entry in items
                  if entry["Object"]["class_id"] == 1683]
        self.assertTrue(all(label.isascii() for label in labels), "The compact native font substitutes Unicode glyphs")
        self.assertIn("PARTIAL RATIO / OUTPUT Hz", labels)
        self.assertIn("1024x / 20k", labels)

    def test_native_output_uses_decibel_values_and_default_origin(self):
        document = self.build_device()
        atoms = document["body"]["fields"]["child_components#173"]["value"]
        output, = (entry["Object"]["fields"] for entry in atoms
                   if entry["Object"]["fields"].get("preset_identifier#701", {}).get("value") == "OUTPUT")
        self.assertEqual(output["value#712"]["value"], -6.0)
        value_type = output["value_type#702"]["value"]["fields"]
        expected = {"min#292": -36.0, "max#293": 6.0, "default_value#891": -6.0,
                    "domain#294": 1, "engine_domain#295": 1, "unit#296": 2, "value_origin#3014": 3}
        for key, value in expected.items():
            self.assertEqual(value_type[key]["value"], value, f"Output requires {key} = {value} for native dB formatting")

    def test_dice_routes_only_to_the_upper_partial_faders(self):
        built = self.build_device()
        body = built["body"]
        atoms = [entry["Object"] for entry in body["fields"]["child_components#173"]["value"]]
        owned = list(document_graph.iter_owned_objects(body))
        by_id = {atom["fields"].get("preset_identifier#701", {}).get("value"): atom for atom in atoms}

        def inputs(atom):
            return atom["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]

        def source_of(atom, inlet=0):
            connection = inputs(atom)[inlet]
            fields = connection["Object"]["fields"]
            source = owned[fields["source_component#248"]["value"] - 1]
            return source, fields["outport_index#249"]["value"]

        dice, _ = source_of(by_id["H02"])
        selected_bank, _ = source_of(dice)
        self.assertIs(selected_bank, by_id["VIEW"])
        counter, _ = source_of(dice, 1)
        trigger, _ = source_of(counter)
        self.assertIs(trigger, by_id["DICE"])
        for port, identifier in enumerate(f"{bank}{n:02}" for bank in "HDA" for n in range(2, 33)):
            fader = by_id[identifier]
            self.assertEqual(fader["class_id"], 2037)
            source, outlet = source_of(fader)
            self.assertIs(source, dice)
            self.assertEqual(outlet, port)
        for root in ("H01", "D01", "A01"):
            self.assertEqual(by_id[root]["class_id"], 289)
            self.assertEqual(inputs(by_id[root]), [])

    def test_spectrum_has_one_passive_native_stroke_per_partial(self):
        bindings, expressions = [], []
        chart = spectrum.build(bindings, expressions)
        self.assertTrue(preflight.has_passive_display_lines(chart, []))
        strokes = chart["fields"]["items#6221"]["value"]
        self.assertEqual(len(strokes), 64)
        tips = [stroke["Object"]["fields"]["items#6221"]["value"][1]["Object"] for stroke in strokes]
        bound_tips = {
            id(target): expr["fields"]["expression#6274"]["value"]
            for expr, (_, target) in zip(expressions, bindings)
            if expr["fields"]["attribute_id#6316"]["value"] == 6501
        }
        self.assertEqual(bound_tips[id(tips[0])], "H01")
        self.assertEqual(bound_tips[id(tips[1])], "(H02) / ((ROLLOFF * 3.9068905956).exp2)")
        self.assertEqual(bound_tips[id(tips[2])], "(H03) / ((ROLLOFF * 4.3923174228).exp2)")
        self.assertEqual(bound_tips[id(tips[-1])], f"(TAIL*0.0300000000) / ((ROLLOFF * {math.log2(387):.10f}).exp2)")
        tips[0]["fields"]["is_interactive#6499"]["value"] = True
        self.assertFalse(preflight.has_passive_display_lines(chart, []))

    def test_init_preset_uses_native_polyphony_loader_metadata_and_current_drawing(self):
        project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        binaries = dict.fromkeys(project["sources"]["nitro"], b"")
        with patch("devices.filar.build.configure_core"):
            built = assemble_document(project, binaries)
        document = init_preset.document(project, built)
        self.check_init_preset(project, built, document)

    def check_init_preset(self, project, built, document):
        self.assertEqual(document["metadata"]["class_id"], 4)
        self.assertEqual(document["metadata"]["class_name"], "meta")
        device = document["body"]["fields"]["#5153"]["value"]["fields"]
        self.assertEqual(device["#153"]["value"], project["identity"]["uuid"])
        voice, rolloff, *drawing_states = device["#164"]["value"]["fields"]["child_presets#524"]["value"]
        self.assertEqual(voice["Object"]["fields"]["identifier#697"]["value"], "POLY")
        self.assertEqual(rolloff["Object"]["class_id"], 133)
        self.assertEqual(rolloff["Object"]["fields"]["identifier#697"]["value"], "ROLLOFF")
        self.assertEqual(rolloff["Object"]["fields"]["value#310"]["value"], 0.5)
        self.assertEqual(voice["Object"]["fields"]["#10495"]["value"], 8)
        atoms = built["body"]["fields"]["child_components#173"]["value"]
        drawings = [entry["Object"]["fields"] for entry in atoms if entry["Object"]["class_id"] == 5512]
        self.assertEqual(len(drawings), 1 + panel_layout.SONOGRAM_TILES)
        self.assertEqual(len(drawing_states), len(drawings), "Init must include the backdrop and all sonogram drawing states")
        self.assertEqual(len({drawing["preset_identifier#701"]["value"] for drawing in drawings}), len(drawings))
        for drawing_state, drawing in zip(drawing_states, drawings, strict=True):
            self.assertEqual(drawing_state["Object"]["class_id"], 5516)
            saved = drawing_state["Object"]["fields"]
            self.assertEqual(saved["identifier#697"], drawing["preset_identifier#701"])
            self.assertEqual(saved["#16331"]["value"], drawing["#16316"]["value"])

    def test_sonogram_reads_shared_output_and_draws_behind_partial_bars(self):
        body = self.build_device()["body"]
        owned = list(document_graph.iter_owned_objects(body))

        def inputs(atom):
            settings = atom["fields"]["settings#6194"]["value"]["fields"]
            return [entry["Object"]["fields"] for entry in settings["inport_connections#614"]["value"]]

        def source(wire):
            return owned[wire["source_component#248"]["value"] - 1]

        output, = body["fields"]["proxy_out_ports#178"]["value"]
        voice_sum = source(inputs(output["Object"])[0])
        self.assertEqual(voice_sum["class_id"], 303)
        panel = body["fields"]["panels#6213"]["value"][0]["Object"]
        root = panel["fields"]["root_item#6212"]["value"]
        items = [item["Object"] for item in root["fields"]["items#6221"]["value"]]
        backdrop = owned[items[0]["fields"]["data_model#6220"]["value"] - 1]
        self.assertTrue(backdrop["fields"]["prevent_parent_from_sleeping#11002"]["value"],
                        "The visible panel must keep Dice awake between notes")
        tiles = items[1:1 + panel_layout.SONOGRAM_TILES]
        self.assertTrue(all(item["class_id"] == 5517 for item in tiles))
        self.assertTrue(any(item["class_id"] == 1804 for item in items[1 + len(tiles):]))
        x, y, width, height = panel_layout.SPECTRUM
        tile_width = width // panel_layout.SONOGRAM_TILES
        self.assertEqual(tile_width * len(tiles), width)
        for index, tile in enumerate(tiles):
            bounds = tile["fields"]["layout_settings#6226"]["value"]["fields"]
            actual = tuple(bounds[field]["value"] for field in ("x#6215", "y#6216", "width#6217", "height#6218"))
            self.assertEqual(actual, (x + index * tile_width, y, tile_width, height))
            drawing = owned[tile["fields"]["data_model#6220"]["value"] - 1]
            low, high, *_ = inputs(drawing)
            history = source(low)
            self.assertIs(source(high), history)
            self.assertEqual([low["outport_index#249"]["value"], high["outport_index#249"]["value"]], [0, 1])
            packet, = inputs(history)
            self.assertEqual(packet["outport_index#249"]["value"], index % 3,
                             f"Sonogram tile {index + 1} must have a dedicated scalar feed")
            frame, = inputs(source(packet))
            self.assertEqual(frame["outport_index#249"]["value"], index // 3)
            signal, = inputs(source(frame))
            self.assertIs(source(signal), voice_sum)

    @unittest.skipUnless(find_spec("skia"), "Skia RuntimeEffect is unavailable")
    def test_sonogram_shader_decodes_every_history_digit_at_full_scale(self):
        shader = (HERE / "sonogram.sksl").read_text(encoding="utf-8")
        self.check_sonogram_pixels(shader)

    def check_sonogram_pixels(self, shader):
        import skia

        effect = skia.RuntimeEffect.MakeForShader("uniform float3 iResolution;\n" + shader)
        builder = skia.RuntimeShaderBuilder(effect)
        def render(low, high, width=80):
            builder.setUniform("iResolution", [float(width), 80.0, 1.0])
            builder.setUniform("audioLow", low)
            builder.setUniform("audioMedium", high)
            surface = skia.Surface(width, 80)
            surface.getCanvas().drawPaint(skia.Paint(Shader=builder.makeShader()))
            return surface.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)

        isolated = render([7.0, 7.0, 0.0, 0.0], [0.0, 0.0, float(7 * 8**7), float(7 * 8**7)])
        maximum = float(8**8 - 1)
        full = render([maximum] * 4, [maximum] * 4)
        self.assertGreater(isolated[76, 4, 0], 200)
        self.assertLess(isolated[4, 4, 0], 16)
        self.assertGreater(isolated[4, 75, 0], 200)
        self.assertLess(isolated[76, 75, 0], 16)
        self.assertTrue((full[4:77:10, 75, 0] > 200).all())
        left = render([0.0] * 4, [0.0, 0.0, maximum, 0.0], width=240)
        right = render([maximum, 0.0, 0.0, 0.0], [0.0] * 4, width=240)
        seam = abs(left[40, -1, :3].astype(int) - right[40, 0, :3].astype(int))
        self.assertLess(seam.max(), 24)

    def test_project_pins_each_pack_instance_and_compiler_profile(self):
        project = json.loads((HERE / "bitwig-project.json").read_text(encoding="utf-8"))
        config = project["preflight"]
        self.assertEqual(preflight.validate_profile_config(config, "project"), [])
        self.assertEqual(config["requiredVoiceLevels"], 32)
        self.assertEqual(config["nitroComponents"][1]["instances"], 16)
        invalid = copy.deepcopy(config)
        invalid["requiredVoiceLevels"] = 31
        self.assertEqual([finding.rule for finding in preflight.validate_profile_config(invalid, "project")],
                         ["CONFIG030"])


def artifact_suite(project, device, preset, dice_binary, evaluate):
    """Run the FILAR regression checks against decoded release artifacts."""
    body = device["body"]
    objects = list(document_graph.iter_owned_objects(body))
    panel = body["fields"]["panels#6213"]["value"][0]["Object"]
    root = panel["fields"]["root_item#6212"]["value"]
    items = [item["Object"] for item in root["fields"]["items#6221"]["value"]]

    def value(obj, key):
        return obj["fields"][key]["value"]

    def layout(item):
        bounds = value(item, "layout_settings#6226")
        return tuple(value(bounds, key) for key in ("x#6215", "y#6216", "width#6217", "height#6218"))

    class BuiltFilarTests(FilarContractTests):
        def build_device(self):
            return device

        def test_serialized_init_matches_the_device(self):
            self.check_init_preset(project, device, preset)

        def test_embedded_sonogram_history_and_seams(self):
            tiles = items[1:1 + panel_layout.SONOGRAM_TILES]
            shaders = {value(objects[value(tile, "data_model#6220") - 1], "#16316") for tile in tiles}
            for shader in shaders:
                self.check_sonogram_pixels(shader)

        def test_embedded_dice_icon_and_trigger_geometry(self):
            import skia

            trigger_id, = (i for i, obj in enumerate(objects, 1)
                           if obj["fields"].get("preset_identifier#701", {}).get("value") == "DICE")
            trigger, = (item for item in items if item["fields"].get("data_model#6220", {}).get("value") == trigger_id)
            icon = items[items.index(trigger) + 1]
            tabs, = (item for item in items if item["class_id"] == 1712)
            self.assertEqual(icon["class_id"], 1719)
            self.assertTrue(value(icon, "is_visible#6309"))
            self.assertTrue(value(trigger, "is_enabled#6310"))
            self.assertEqual(layout(icon), layout(trigger))
            self.assertEqual(layout(trigger)[1], layout(tabs)[1])
            # The native trigger's paint is one row taller than the chooser's.
            self.assertEqual(layout(trigger)[3] + 1, layout(tabs)[3])
            self.assertIn("svg_data#6259", icon["fields"], "A native resource reference rendered blank in Bitwig")
            svg = skia.SVGDOM.MakeFromStream(skia.MemoryStream(value(icon, "svg_data#6259").encode()))
            self.assertIsNotNone(svg, "Dice needs a self-contained, valid SVG")
            surface = skia.Surface(15, 15)
            surface.getCanvas().clear(skia.ColorTRANSPARENT)
            svg.render(surface.getCanvas())
            pixels = surface.makeImageSnapshot().toarray(colorType=skia.ColorType.kRGBA_8888_ColorType)
            self.assertGreater(int((pixels[:, :, 3] > 0).sum()), 50, "Dice SVG paints no visible icon")

        def test_compiled_dice_banks_and_signed_shift_guard(self):
            def walk(node):
                if isinstance(node, AstNode):
                    yield node
                    yield from walk(node.children)
                elif isinstance(node, list):
                    for child in node:
                        yield from walk(child)

            ast = decompile_nitrobin(dice_binary)
            draw, = (node for node in walk(ast)
                     if node.kind == "FunctionDeclaration" and node.children[0] == "draw")
            shift, = (node for node in walk(draw) if node.kind == "ARShiftExpression")
            masks = [node.children[1] for node in walk(draw)
                     if node.kind == "AndExpression" and node.children[0] is shift]
            self.assertEqual(len(masks), 1, "Dice right shift must mask off the host's sign extension")
            mask, = masks
            self.assertEqual(shift.children[1].children[-1], 8)
            self.assertEqual(mask.kind, "IntegerValueExpression")
            self.assertEqual(mask.children[-1], 0xFFFFFF, "The u32 shift is lowered as signed by the host")
            returned, = (node.children[0] for node in walk(draw) if node.kind == "ReturnStatement")
            self.assertEqual(returned.kind, "DivExpression")
            self.assertEqual(returned.children[1].children[-1], 0x1000000)

            sends_by_bank = {}
            for node in walk(ast):
                if node.kind != "IfStatement":
                    continue
                condition, then, _ = node.children
                if condition.kind == "EqExpression" and condition.children[0].children == ["bank"]:
                    bank = condition.children[1].children[-1]
                    self.assertNotIn(bank, sends_by_bank)
                    sends_by_bank[bank] = [send.children[0] for send in walk(then) if send.kind == "SendStatement"]
            self.assertEqual(sends_by_bank, {
                bank: [f"{name}_{partial:02}" for partial in range(2, 33)]
                for bank, name in enumerate(("level", "decay", "attack"))
            })
            self.assertEqual(sum(node.kind == "SendStatement" for node in walk(ast)), 93)

        def test_serialized_spectrum_moves_and_tracks_gain_in_bitwig_evaluator(self):
            chart, = (item for item in items if item["class_id"] == 1804)
            strokes = [entry["Object"] for entry in value(chart, "items#6221")]
            self.assertEqual(len(strokes), 64)
            self.assertTrue(preflight.has_passive_display_lines(chart, objects))
            bindings = [(value(entry["Object"], "panel_item#6275"),
                         value(entry["Object"], "attribute_id#6316"),
                         value(entry["Object"], "expression#6274"))
                        for entry in value(panel, "expressions#6277")]
            expressions = {(item, attribute): expression for item, attribute, expression in bindings}
            self.assertEqual(len(expressions), len(bindings), "Duplicate panel expression binding")
            indices = {id(item): index for index, item in enumerate(objects, 1)}
            cases = []

            def expect(n, target, attribute, controls, expected, fixed=False):
                source = expressions.get((indices[id(target)], attribute))
                if source is None and fixed:
                    field, = (entry["value"] for key, entry in target["fields"].items() if key.endswith(f"#{attribute}"))
                    self.assertEqual(field, expected)
                else:
                    self.assertIsNotNone(source, f"H{n:02}: missing native attribute {attribute}")
                    cases.append((f"H{n:02} attribute {attribute}", controls, source, expected))

            for spread, bend, rolloff, enabled in ((0, 0, 0, True), (-3, -1, 0.5, True),
                                                    (3, 1, 1, True), (0, 0, 0.5, False)):
                controls = {f"H{n:02}": n / 32 if enabled else 0.0 for n in range(1, 33)}
                controls.update(SPREAD=spread, BEND=bend, ROLLOFF=rolloff, TAIL=0.8 if enabled else 0.0)
                for n, stroke in enumerate(strokes, 1):
                    base, tip = (entry["Object"] for entry in value(stroke, "items#6221"))
                    self.assertGreater(value(stroke, "line_width#7243"), 0)
                    self.assertEqual(value(base, "offset_y#6501"), 0)
                    octave = math.log2(reference.ratio(n, spread, bend))
                    level = controls[f"H{n:02}"] if n <= 32 else reference.tail_level(n, controls["TAIL"])
                    expect(n, base, 6500, controls, octave, fixed=n == 1)
                    expect(n, tip, 6500, controls, octave, fixed=n == 1)
                    expect(n, tip, 6501, controls, level * reference.rolloff_gain(n, rolloff))
                    expect(n, stroke, 6309, controls, level > 0)

            results = evaluate([(controls, expression) for _, controls, expression, _ in cases])
            for (label, _, expression, expected), actual in zip(cases, results, strict=True):
                message = f"{label}: {expression} -> {actual}, expected {expected}"
                if isinstance(expected, bool):
                    self.assertEqual(actual, str(expected).lower(), message)
                else:
                    self.assertFalse(actual.startswith("ERROR:"), message)
                    self.assertAlmostEqual(float(actual), expected, delta=1e-9, msg=message)

    return unittest.TestSuite(BuiltFilarTests(name) for name in (
        "test_panel_uses_full_width_with_spectrum_legends",
        "test_native_output_uses_decibel_values_and_default_origin",
        "test_serialized_init_matches_the_device",
        "test_sonogram_reads_shared_output_and_draws_behind_partial_bars",
        "test_embedded_sonogram_history_and_seams",
        "test_serialized_spectrum_moves_and_tracks_gain_in_bitwig_evaluator",
        "test_dice_routes_only_to_the_upper_partial_faders",
        "test_embedded_dice_icon_and_trigger_geometry",
        "test_compiled_dice_banks_and_signed_shift_guard",
    ))


if __name__ == "__main__":
    unittest.main()
