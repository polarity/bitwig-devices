"""Regression tests for the shared preflight document lints."""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "modulators" / "gesture-loop"
sys.path.insert(0, str(ROOT / "scripts"))

import document_lints as lints  # noqa: E402


def load(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


def build_document() -> dict:
    builder = load(WORKSPACE / "build.py", "document_lints_gesture_loop_build")
    shell = load(WORKSPACE / "current_format.py", "document_lints_gesture_loop_shell")
    ast, panel_ast = builder.load_asts()
    panel_items, graph_components, panel_size = builder.editor_contracts()
    return builder.build_document(shell.modulator_shell(), shell.component_templates(), ast,
                                  panel_ast, panel_items, graph_components, panel_size)


def sonogram_fixture(sections=1, *, revision=None):
    from devices.common.panel_helpers import connection, obj, value as v
    from devices.common.grid_module import constant, owned, settings

    body = obj(1904, "", {
        "device_UUID#6369": v("Uuid", "39e52c1c-4642-4f1e-9bc5-83b036beb1c1"),
        "device_revision#13647": v("Byte", revision or 1 + sections),
    })
    children = [obj(1721, "", {})]
    body["fields"]["child_components#173"] = owned(children)

    def add(atom):
        body["fields"]["child_components#173"]["value"].append({"Object": atom})
        return next(index for index, item in enumerate(lints.owned_objects(body), 1) if item is atom)

    feeds = [[] for _ in range(sections)]
    vector_pairs = {10: 3, 11: 3, 12: 2}.get(revision, 0)
    for bank in range(2):
        source_id, source_port = 2, 1 + bank
        for section in range(sections):
            if section:
                source_id = add(obj(1721, "", {
                    "settings#6194": settings(0, 0, [connection(source_id, source_port)]),
                }))
                source_port = 0
            if vector_pairs:
                vector_split = add(obj(1721, "", {
                    "settings#6194": settings(0, 0, [connection(source_id, source_port)]),
                    "nitro_outputs#15757": owned([obj(2428, "", {"#8559": v("Int32", 1)}) for _ in range(vector_pairs)]),
                }))
            output_counts = {8: (2, 2), 9: (3, 1)}.get(revision, (3,))
            if vector_pairs:
                output_counts = (2,) * vector_pairs
            for pair, output_count in enumerate(output_counts):
                links = [connection(vector_split, pair)] if vector_pairs else [connection(source_id, source_port)]
                if revision == 8:
                    links.append(constant(pair))
                splitter = add(obj(1721, "", {
                    "settings#6194": settings(0, 0, links),
                    "nitro_outputs#15757": owned([obj(2428, "", {"#8559": v("Int32", 1)})
                                                  for _ in range(output_count)]),
                }))
                feeds[section].extend((splitter, port) for port in range(output_count))
    lanes = []
    for index, (splitter, port) in enumerate(feed for section in feeds for feed in section):
        lane = connection(splitter, port)
        lanes.append(lane["Object"]["fields"])
        history = add(obj(1721, "", {"settings#6194": settings(0, 0, [lane])}))
        add(obj(5512, "", {
            "preset_identifier#701": v("String", f"SONOGRAM_TILE_{index}"),
            "settings#6194": settings(0, 0, [connection(history, index) for index in range(3)]),
        }))
    document = {"body": body, "metadata": {"fields": {"type": v("String", "application/bitwig-module")}}}
    return document, lanes


class DocumentLintTests(unittest.TestCase):
    def test_fixed_maximized_grid_reports_the_spurlauf_resize_regression(self):
        from devices.common.panel_helpers import obj, value as v
        expanded = obj(1680, "panel", {"root_item#6212": v("Object", obj(1681, "grid", {}))})
        root = obj(151, "device", {"panels#6213": v("ObjectList", [{"Object": expanded}]),
                                  "maximized_panel#7549": v("ObjectRef", 2)})
        self.assertEqual(["PANEL030"], [f.rule for f in lints.lint_maximized_layout({"body": root})])
        expanded["fields"]["root_item#6212"] = v("Object", obj(1679, "box", {}))
        expanded["fields"]["width_is_resizeable#10404"] = v("Bool", True)
        expanded["fields"]["height_is_resizeable#10405"] = v("Bool", True)
        self.assertFalse(lints.lint_maximized_layout({"body": root}))

    def test_short_modulator_chooser_requires_an_explicit_empty_caption(self):
        from devices.common import modulator as m

        chooser = m.panel_item(1714, "popup_chooser_panel_item", None, [], {
            "style#6266": m.v("Byte", 7),
            "data_model#6220": m.v("Object", m.obj(180, "indexed_value_atom", {
                "name#374": m.v("String", "Scale"),
            })),
            "layout_settings#6226": m.v("Object", m.layout(0, 10, 12, 3)),
        })
        panel = m.obj(1680, "panel", {
            "name#6211": m.v("String", "Main"), "width#6232": m.v("Byte", 17), "height#6233": m.v("Byte", 17),
            "root_item#6212": m.v("Object", m.obj(1681, "grid_panel_item", {
                "items#6221": m.v("ObjectList", [{"Object": chooser}]),
            })),
        })
        document = {"metadata": {"fields": {"type": m.v("String", lints.MODULATOR_TYPE)}},
                    "body": m.obj(1735, "modulator_contents", {"panels#6213": m.v("ObjectList", [{"Object": panel}])})}
        self.assertIn("PANEL027", [finding.rule for finding in lints.lint_modulator_panel(document)])
        chooser["fields"]["style#6266"] = m.v("Byte", 1)
        self.assertEqual([], lints.lint_modulator_panel(document))  # Native compact style is distinct.
        chooser["fields"]["style#6266"] = m.v("Byte", 7)
        chooser["fields"]["title#6241"] = m.v("String", "")
        self.assertEqual([], lints.lint_modulator_panel(document))
        del chooser["fields"]["title#6241"]
        chooser["fields"]["layout_settings#6226"] = m.v("Object", m.layout(0, 10, 12, 5))
        self.assertEqual([], lints.lint_modulator_panel(document))

    @classmethod
    def setUpClass(cls) -> None:
        cls.reference = build_document()

    def setUp(self) -> None:
        self.document = copy.deepcopy(self.reference)
        self.body = self.document["body"]
        self.objects = list(lints.owned_objects(self.body))

    def rules(self) -> list[tuple[str, str]]:
        return [(item.severity, item.rule) for item in lints.lint_document(self.document)]

    def one(self, class_id: int) -> dict:
        found = [item for item in self.objects if item["class_id"] == class_id]
        self.assertEqual(1, len(found))
        return found[0]

    def number(self, target: dict) -> int:
        return next(index for index, item in enumerate(self.objects, 1) if item is target)

    def panel_item(self, class_id: int) -> dict:
        return self.one(class_id)

    def layout(self, item: dict) -> dict:
        return item["fields"]["layout_settings#6226"]["value"]["fields"]

    def test_current_gesture_loop_document_is_clean(self) -> None:
        self.assertEqual([], self.rules())

    def test_saved_array_event_restore_reproduces_cold_recall_failure(self) -> None:
        core = next(item for item in self.objects if item["class_id"] == 1721
                    and len(item["fields"]["nitro_inputs#15756"]["value"]) > 3)
        port = core["fields"]["nitro_inputs#15756"]["value"][3]["Object"]["fields"]
        port["kind#8561"]["value"] = 2
        self.assertIn(("error", "RECALL001"), self.rules())

    def test_read_only_array_event_input_does_not_require_feedback_recall(self) -> None:
        core = next(item for item in self.objects if item["class_id"] == 1721
                    and len(item["fields"]["nitro_inputs#15756"]["value"]) > 3)
        port = core["fields"]["nitro_inputs#15756"]["value"][3]["Object"]["fields"]
        port["kind#8561"]["value"] = 2
        connections = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"]
        state = connections[3]["Object"]["fields"]["source_component#248"]["value"]
        state["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"] = []
        self.assertEqual([], lints.lint_saved_array_restore(self.document))

    def test_grid_inspector_cannot_expand_the_native_sidebar(self) -> None:
        from devices.common.grid_module import owned, panel_item
        from devices.common.panel_helpers import obj, value as v

        control = panel_item(1702, "", (2, 4, 35, 7), {})
        root = obj(1681, "", {"items#6221": owned([control])})
        width = v("Byte", 39)
        inspector = obj(1680, "", {"width#6232": width, "root_item#6212": v("Object", root)})
        body = obj(1904, "", {"panels#6213": owned([inspector]), "inspector_panel#9820": v("ObjectRef", 2)})
        document = {"body": body, "metadata": {"fields": {"type": v("String", "application/bitwig-module")}}}
        self.assertEqual([], lints.lint_grid_inspector_width(document))
        width["value"] = 44
        (finding,) = lints.lint_grid_inspector_width(document)
        self.assertEqual("PANEL025", finding.rule)
        width["value"] = 39
        self.layout(control)["width#6217"]["value"] = 40
        (finding,) = lints.lint_grid_inspector_width(document)
        self.assertIn("content exceeds", finding.message)

    def test_grid_drawing_rejects_a_direct_link_across_voice_scopes(self) -> None:
        from devices.common.grid_module import owned, settings
        from devices.common.panel_helpers import connection, obj, value as v

        core = obj(1721, "", {"settings#6194": settings(0, 0, polyphonic=True)})
        drawing = obj(5512, "", {
            "settings#6194": settings(0, 0, [connection(2)] + [connection() for _ in range(8)],
                                      polyphonic=False),
        })
        document = {
            "body": obj(1904, "", {"child_components#173": owned([core, drawing])}),
            "metadata": {"fields": {"type": v("String", "application/bitwig-module")}},
        }
        (finding,) = lints.lint_grid_drawing_voice_scope(document)
        self.assertEqual("PANEL026", finding.rule)
        # Both scopes can be valid when the directly connected components agree.
        for polyphonic in (False, True):
            core["fields"]["settings#6194"] = settings(0, 0, polyphonic=polyphonic)
            drawing["fields"]["settings#6194"] = settings(
                0, 0, [connection(2)] + [connection() for _ in range(8)], polyphonic=polyphonic)
            self.assertEqual([], lints.lint_grid_drawing_voice_scope(document))

    def test_sonogram_rejects_a_duplicated_scalar_tile_feed(self) -> None:
        document, lanes = sonogram_fixture()
        self.assertEqual([], lints.lint_sonogram_tile_feeds(document))
        lanes[4]["outport_index#249"]["value"] = 0
        findings = lints.lint_sonogram_tile_feeds(document)
        self.assertEqual(["PANEL023"], [finding.rule for finding in findings])
        self.assertIn("SONOGRAM_TILE_4", findings[0].message)

    def test_sonogram_older_tiles_need_a_delayed_feed(self) -> None:
        document, lanes = sonogram_fixture(sections=2)
        self.assertEqual([], lints.lint_sonogram_tile_feeds(document))
        lanes[6]["source_component#248"]["value"] = lanes[0]["source_component#248"]["value"]
        findings = lints.lint_sonogram_tile_feeds(document)
        self.assertEqual(["PANEL023"], [finding.rule for finding in findings])
        self.assertIn("SONOGRAM_TILE_6", findings[0].message)

    def test_sonogram_checks_each_lane_pair_and_both_history_delays(self) -> None:
        for target, wrong_source in ((2, 0), (16, 8)):
            document, lanes = sonogram_fixture(sections=3, revision=8)
            self.assertEqual([], lints.lint_sonogram_tile_feeds(document))
            lanes[target]["source_component#248"]["value"] = lanes[wrong_source]["source_component#248"]["value"]
            (finding,) = lints.lint_sonogram_tile_feeds(document)
            self.assertEqual("PANEL023", finding.rule)
            self.assertIn(f"SONOGRAM_TILE_{target}", finding.message)

    def test_sonogram_checks_dedicated_fourth_lane(self) -> None:
        document, lanes = sonogram_fixture(sections=3, revision=9)
        self.assertEqual([], lints.lint_sonogram_tile_feeds(document))
        lanes[3]["source_component#248"]["value"] = lanes[0]["source_component#248"]["value"]
        (finding,) = lints.lint_sonogram_tile_feeds(document)
        self.assertIn("SONOGRAM_TILE_3", finding.message)

    def test_sonogram_rejects_wrong_packed_pair_in_the_oldest_section(self) -> None:
        for revision, sections in ((10, 4), (12, 2)):
            with self.subTest(revision=revision):
                document, lanes = sonogram_fixture(sections=sections, revision=revision)
                self.assertEqual([], lints.lint_sonogram_tile_feeds(document))
                target = len(lanes) - 2
                lanes[target]["source_component#248"]["value"] = lanes[target - 2]["source_component#248"]["value"]
                (finding,) = lints.lint_sonogram_tile_feeds(document)
                self.assertEqual("PANEL023", finding.rule)
                self.assertIn(f"SONOGRAM_TILE_{target}", finding.message)

    def test_vectorscope_rejects_duplicate_quadrant_feeds(self) -> None:
        from devices.common.grid_module import owned, settings
        from devices.common.panel_helpers import connection, obj, value as v

        body = obj(1904, "", {
            "device_UUID#6369": v("Uuid", "6e988a57-2a23-4283-b1a8-39768b391545"),
            "device_revision#13647": v("Byte", 4),
            "child_components#173": owned([]),
        })

        def add(class_id, links, **fields):
            atom = obj(class_id, "", {"settings#6194": settings(0, 0, links), **fields})
            body["fields"]["child_components#173"]["value"].append({"Object": atom})
            return next(index for index, item in enumerate(lints.owned_objects(body), 1) if item is atom)

        feeder = add(1721, [])
        root = add(1721, [connection(feeder, 2)])
        rows = [add(1721, [connection(root, row)]) for row in range(2)]
        feeds = [connection(rows[index // 2], index % 2) for index in range(4)]
        for index, feed in enumerate(feeds):
            blur = add(1721, [feed])
            add(5512, [connection(blur, output) for output in range(3)] + [connection() for _ in range(6)],
                **{"preset_identifier#701": v("String", f"VECTORSCOPE_PHOSPHOR_{index}")})
        document = {"body": body, "metadata": {"fields": {"type": v("String", "application/bitwig-module")}}}
        self.assertEqual([], lints.lint_vectorscope_tile_feeds(document))
        feeds[3]["Object"]["fields"]["outport_index#249"]["value"] = 0
        (finding,) = lints.lint_vectorscope_tile_feeds(document)
        self.assertEqual("PANEL024", finding.rule)
        self.assertIn("VECTORSCOPE_PHOSPHOR_3", finding.message)

        body["fields"]["device_revision#13647"]["value"] = 10
        components = body["fields"]["child_components#173"]["value"]
        del components[1:]
        feed = connection(feeder, 2)
        blur = add(1721, [feed])
        add(5512, [connection(blur, output) for output in range(3)] + [connection() for _ in range(6)],
            **{"preset_identifier#701": v("String", "VECTORSCOPE_PHOSPHOR_0")})
        self.assertEqual([], lints.lint_vectorscope_tile_feeds(document))
        components.append({"Object": obj(5512, "", {"preset_identifier#701": v("String", "VECTORSCOPE_PHOSPHOR_1")})})
        self.assertEqual("PANEL024", lints.lint_vectorscope_tile_feeds(document)[0].rule)
        components.pop()
        feed["Object"]["fields"]["outport_index#249"]["value"] = 1
        self.assertIn("motion blur input feed", lints.lint_vectorscope_tile_feeds(document)[0].message)

    def test_panel_expression_reads_indexed_atom_as_an_integer(self) -> None:
        atom = {"class_id": 180, "fields": {
            "preset_identifier#701": {"type": "String", "value": "GRID"},
        }}
        source = {"type": "String", "value": "GRID.value == 0 ? 4.0 : 2.0"}
        expression = {"class_id": 1728, "fields": {"expression#6274": source}}
        action = {"class_id": 3405, "fields": {
            "click_action#10185": {"type": "String", "value": "SELECTED.set_value(GRID.value)"},
            "items#6221": {"type": "ObjectList", "value": [{"Object": expression}]},
        }}
        document = {"body": {"fields": {"items": {
            "type": "ObjectList", "value": [{"Object": atom}, {"Object": action}],
        }}}}
        self.assertEqual([("error", "PANEL021")],
                         [(f.severity, f.rule) for f in lints.lint_document(document)])
        source["value"] = "GRID == 0 ? 4.0 : 2.0"
        self.assertEqual([], lints.lint_document(document))

    def test_clickable_stack_needs_a_child_to_size_its_hit_area(self) -> None:
        fields = {
            "click_action#10185": {"type": "String", "value": "SLICE.set_value(1)"},
            "items#6221": {"type": "ObjectList", "value": []},
        }
        document = {"body": {"class_id": 3405, "fields": fields}}
        self.assertEqual(["PANEL020"], [item.rule for item in lints.lint_clickable_containers(document)])
        fields["items#6221"]["value"].append({"Object": {"class_id": 1683, "fields": {}}})
        self.assertEqual([], lints.lint_clickable_containers(document))

    def test_device_range_version_is_rejected_for_a_modulator(self) -> None:
        self.document["header"]["document_version"] = 207
        self.assertEqual([("error", "DOC003")], self.rules())
        self.document["header"]["document_version"] = 202
        self.assertEqual([], self.rules())

    def test_device_documents_keep_their_own_version_range(self) -> None:
        self.document["metadata"]["fields"]["type"]["value"] = "application/bitwig-device"
        self.document["header"]["document_version"] = 207
        self.assertNotIn(("error", "DOC003"), self.rules())
        self.document["header"]["document_version"] = 210
        self.assertIn(("error", "DOC003"), self.rules())

    def test_grid_module_sort_order_matches_host_range(self) -> None:
        order = {"type": "Byte", "value": 99}
        document = {"body": {"class_id": 1904, "fields": {"sort_order#10243": order}}}
        for value in (99, 10, -10, -9, 0, 8, 9):
            with self.subTest(value=value):
                order["value"] = value
                expected = [] if -9 <= value <= 9 else ["DOC004"]
                self.assertEqual(expected, [item.rule for item in lints.lint_document(document)])

    def test_grid_toggle_with_title_must_render_text_or_an_icon(self) -> None:
        toggle = {"class_id": 1702, "fields": {
            "title#6241": {"type": "String", "value": "Loop"},
            "label_style#6267": {"type": "Byte", "value": 1},
        }}
        document = {
            "metadata": {"fields": {"type": {"value": "application/bitwig-module"}}},
            "body": toggle,
        }
        self.assertEqual(["PANEL022"], [item.rule for item in lints.lint_document(document)])
        toggle["fields"]["icon_name#6239"] = {"type": "String", "value": "loop"}
        self.assertEqual([], lints.lint_document(document))
        del toggle["fields"]["icon_name#6239"]
        toggle["fields"]["label_style#6267"]["value"] = 0
        self.assertEqual([], lints.lint_document(document))

    def test_modulation_source_missing_from_root_children_is_reported(self) -> None:
        source = self.one(1929)
        children = self.body["fields"]["child_components#173"]["value"]
        reference = {"ObjectRef": self.number(source)}
        self.assertIn(reference, children)
        children.remove(reference)
        self.assertEqual([("error", "GRAPH003")], self.rules())

    def test_root_children_cannot_reference_desktop_settings(self) -> None:
        settings = next(item for item in self.objects if item["class_id"] == 17)
        children = self.body["fields"]["child_components#173"]["value"]
        children.append({"ObjectRef": self.number(settings)})
        self.assertIn(("error", "GRAPH008"), self.rules())

    def test_scalar_output_on_a_drawing_input_is_reported(self) -> None:
        drawing = self.one(5512)
        loop = next(item for item in self.objects if item["class_id"] == 1721
                    and any(lints._value(port, "#8557") == "control"
                            for port in lints._list(item, "#15756", self.objects)))
        connection = drawing["fields"]["settings#6194"]["value"]["fields"][
            "inport_connections#614"]["value"][0]["Object"]["fields"]
        connection["source_component#248"] = {"type": "ObjectRef", "value": self.number(loop)}
        connection["outport_index#249"]["value"] = 1
        self.assertEqual([("error", "ABI035")], self.rules())

    def test_connection_beyond_the_nitro_output_table_is_reported(self) -> None:
        drawing = self.one(5512)
        connection = drawing["fields"]["settings#6194"]["value"]["fields"][
            "inport_connections#614"]["value"][1]["Object"]["fields"]
        connection["outport_index#249"]["value"] = 5
        self.assertEqual([("error", "GRAPH004")], self.rules())

    def test_main_panel_taller_than_the_modulator_slot_is_reported(self) -> None:
        panel = self.one(1680)
        panel["fields"]["height#6233"]["value"] = 20
        self.layout(self.panel_item(1717))["y#6216"]["value"] = 16
        self.assertEqual([("error", "PANEL016"), ("error", "PANEL016")], self.rules())

    def test_narrow_mapping_button_is_reported(self) -> None:
        layout = self.layout(self.panel_item(1717))
        layout["x#6215"]["value"] = 13
        layout["width#6217"]["value"] = 4
        self.assertEqual([("error", "PANEL017")], self.rules())

    def test_large_icon_over_a_toggle_is_a_warning(self) -> None:
        image = self.panel_item(1719)
        svg = image["fields"]["svg_data#6259"]
        svg["value"] = svg["value"].replace('height="9"', 'height="15"')
        self.assertEqual([("warning", "PANEL018")], self.rules())

    def test_two_word_name_field_default_is_a_warning(self) -> None:
        self.one(1754)["fields"]["value#6391"]["value"] = "Gesture Loop"
        self.assertEqual([("warning", "PANEL019")], self.rules())


class ChainDelayLintTests(unittest.TestCase):
    def test_parallel_chain_latency_regressions(self) -> None:
        from devices.common.panel_helpers import connection
        from devices.normalizer.current_format import component_settings, obj, value

        def component(class_id, source, port, latency=None):
            inputs = [connection(source, port)]
            if latency is not None:
                inputs.append(connection(source, latency))
            return obj(class_id, "", {
                "settings#6194": value("Object", component_settings(connections=inputs)),
            })

        def document(marker_class, parallel_dry):
            splitter = obj(1721, "", {"nitro_outputs#15757": value("ObjectList", [
                {"Object": obj(2428, "", {"kind#8561": value("Byte", kind)})} for kind in (1, 1, 3)
            ])})
            children = [{"Object": splitter}]
            body = obj(151, "", {"child_components#173": value("ObjectList", children)})
            splitter_id = 2
            band_inputs = []
            for port in range(2):
                source, output = splitter_id, port
                if marker_class is not None:
                    source = len(list(lints.owned_objects(body))) + 1
                    latency = 2 if marker_class == 1438 else None
                    children.append({"Object": component(marker_class, splitter_id, port, latency)})
                    output = 0
                band_inputs.append(connection(source, output))
                children.append({"Object": component(587, source, output)})
                if parallel_dry:
                    children.append({"Object": component(1371, source, output)})
            if not parallel_dry:
                dry_sum = len(list(lints.owned_objects(body))) + 1
                children.append({"Object": obj(1721, "", {
                    "settings#6194": value("Object", component_settings(connections=band_inputs)),
                    "nitro_outputs#15757": value("ObjectList", [
                        {"Object": obj(2428, "", {"kind#8561": value("Byte", 1)})},
                    ]),
                })})
                children.append({"Object": component(1371, dry_sum, 0)})
            return {"body": body}

        for marker_class, parallel_dry, expected in (
            (None, True, ["GRAPH005"]), (1438, True, ["GRAPH006"]),
            (1437, True, ["GRAPH007"]), (1437, False, []),
        ):
            with self.subTest(marker_class=marker_class, parallel_dry=parallel_dry):
                findings = lints.lint_document(document(marker_class, parallel_dry))
                self.assertEqual([("error", rule) for rule in expected], [
                    (finding.severity, finding.rule) for finding in findings
                    if finding.rule in {"GRAPH005", "GRAPH006", "GRAPH007"}
                ])


class ModulatorPreflightTests(unittest.TestCase):
    def test_declared_cold_recall_blocks_without_compiler_inputs(self) -> None:
        import json
        import tempfile

        preflight = load(ROOT / "scripts" / "modulator_preflight.py", "document_lints_modulator_preflight")
        project = json.loads((WORKSPACE / "bitwig-project.json").read_text(encoding="utf-8"))
        project["adapter"]["argv"] = ["python", "{workspace}/build.py", "--output", "{output}"]
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "bitwig-project.json"
            contract.write_text(json.dumps(project), encoding="utf-8")
            result = preflight.preflight(WORKSPACE, contract)
        self.assertEqual("fail", result["status"], result["findings"])
        statuses = {check["name"]: check["status"] for check in result["checks"]}
        self.assertEqual("pass", statuses["Deterministic build"])
        self.assertEqual("pass", statuses["Host-regression document lints"])
        self.assertEqual("pass", statuses["Embedded SkSL"])
        self.assertEqual("skip", statuses["Readable source equals built AST"])
        self.assertEqual("fail", statuses["Cold-recall regression tests"])
        self.assertEqual(["RECALL002"], [item["rule"] for item in result["findings"] if item["severity"] == "error"])

    def test_every_registered_nitro_source_has_an_ast_builder(self) -> None:
        import json
        project = json.loads((WORKSPACE / "bitwig-project.json").read_text(encoding="utf-8"))
        ast = load(WORKSPACE / "nitro_ast.py", "document_lints_gesture_loop_ast")
        self.assertEqual(sorted(project["sources"]["nitro"]), sorted(ast.SOURCES))

if __name__ == "__main__":
    unittest.main()
