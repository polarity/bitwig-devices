"""Original synthetic panel fixtures for offline overlap diagnostics."""
import copy
import unittest

from tests.test_device_preflight import preflight


def value(data, kind="String"):
    return {"type": kind, "value": data}


def item(name, x=0, y=0, width=10, height=4, *, children=None, kind=1683, visible=True):
    fields = {
        "text#6219": value(name),
        "is_visible#6309": value(visible, "Bool"),
        "layout_settings#6226": value({"class_id": 1694, "fields": {
            suffix: value(number, "Int16") for suffix, number in zip(
                ("x#6215", "y#6216", "width#6217", "height#6218"), (x, y, width, height))
        }}, "Object"),
    }
    if children is not None:
        fields["items#6221"] = value([{"Object": child} for child in children], "ObjectList")
    return {"class_id": kind, "fields": fields}


def document(children):
    root = item("root", children=children, kind=1681)
    root["fields"]["layout_settings#6226"] = {"type": "NullObject"}
    panel = {"class_id": 1680, "fields": {
        "width#6232": value(180, "Int16"), "height#6233": value(53, "Int16"),
        "root_item#6212": value(root, "Object"), "expressions#6277": value([], "ObjectList"),
    }}
    return {"body": {"class_id": 151, "fields": {
        "panels#6213": value([{"Object": panel}], "ObjectList"),
    }}}


def condition(doc, target, text, attribute=6309, panel_index=0):
    objects = list(preflight.owned_objects(doc["body"]))
    reference = next(i for i, obj in enumerate(objects, 1) if obj is target)
    panel = doc["body"]["fields"]["panels#6213"]["value"][panel_index]["Object"]
    panel["fields"]["expressions#6277"]["value"].append({"Object": {
        "class_id": 1728, "fields": {
            "panel_item#6275": value(reference, "ObjectRef"),
            "attribute_id#6316": value(attribute, "Int16"), "expression#6274": value(text),
        },
    }})


class PanelOverlapTests(unittest.TestCase):
    def findings(self, children):
        return preflight.inspect_panel_overlaps(document(children))

    def test_ott_label_popup_regression_reports_both_bounds_and_names(self):
        label = item("Down", 157, 30, 13)
        popup = item("High Down", 168, 30, 9, kind=1714)
        findings = self.findings([label, popup])
        self.assertEqual(len(findings), 1)
        self.assertEqual((findings[0].rule, findings[0].severity), ("PANEL005", "warning"))
        for text in ("Down", "High Down", "2 x 4", "items[0]", "items[1]"):
            self.assertIn(text, findings[0].message + findings[0].path)
        label["fields"]["layout_settings#6226"]["value"]["fields"]["width#6217"] = value(9, "Int16")
        self.assertEqual(self.findings([label, popup]), [])

    def test_touching_edges_and_different_rows_are_not_overlaps(self):
        self.assertEqual(self.findings([item("a"), item("b", x=10), item("c", y=4)]), [])

    def test_nested_siblings_use_absolute_positions_but_ancestors_are_layers(self):
        button = item("button", 30, 10, 20, 8, children=[item("caption", 2, 0)], kind=3405)
        button["fields"]["click_action#10185"] = value("BAND.set_value(1)")
        self.assertEqual(self.findings([button]), [])
        group = item("other", 35, 10, 30, 8, children=[item("control")], kind=1681)
        collisions = self.findings([button, group])
        self.assertEqual(len(collisions), 2)  # Both button hit area and caption.
        self.assertTrue(all("(35, 10, 10, 4)" in f.message for f in collisions))

    def test_plain_containers_and_shader_surfaces_are_intentional_backgrounds(self):
        self.assertEqual(self.findings([
            item("background", 0, 0, 180, 53, kind=5517),
            item("frame", children=[], kind=1681), item("label"),
        ]), [])

    def test_hidden_parent_and_overridden_false_default(self):
        child = item("hidden child")
        group = item("page", children=[child], kind=1681, visible=False)
        visible = item("visible")
        doc = document([group, visible])
        self.assertEqual(preflight.inspect_panel_overlaps(doc), [])
        condition(doc, group, "BAND==2")
        self.assertEqual(len(preflight.inspect_panel_overlaps(doc)), 1)

    def test_all_band_states_and_inherited_conditions_are_checked(self):
        low, high = item("low"), item("high")
        group = item("page", children=[low], kind=1681)
        doc = document([group, high])
        condition(doc, group, "BAND==0")
        condition(doc, high, "BAND==2")
        self.assertEqual(preflight.inspect_panel_overlaps(doc), [])
        # Same page now: the previous suppression must not hide a real clash.
        expressions = doc["body"]["fields"]["panels#6213"]["value"][0]["Object"]["fields"]["expressions#6277"]["value"]
        expressions[-1]["Object"]["fields"]["expression#6274"] = value("BAND==0")
        self.assertEqual(len(preflight.inspect_panel_overlaps(doc)), 1)

    def test_unknown_expressions_never_prove_exclusivity(self):
        a, b = item("a"), item("b")
        doc = document([a, b])
        condition(doc, a, "some_function(BAND)")
        condition(doc, b, "!some_function(BAND)")
        findings = preflight.inspect_panel_overlaps(doc)
        self.assertEqual(len(findings), 1)
        self.assertIn("Visibility is unresolved", findings[0].message)

    def test_disabled_controls_still_occupy_space(self):
        a, b = item("a"), item("b")
        a["fields"]["is_enabled#6310"] = value(False, "Bool")
        doc = document([a, b])
        condition(doc, a, "BAND==0", attribute=6310)
        condition(doc, b, "BAND==1", attribute=6310)
        self.assertEqual(len(preflight.inspect_panel_overlaps(doc)), 1)

    def test_multiple_visibility_writers_are_not_conjoined(self):
        a, b = item("a"), item("b")
        doc = document([a, b])
        condition(doc, a, "BAND==0")
        condition(doc, a, "BAND==1")
        self.assertEqual(len(preflight.inspect_panel_overlaps(doc)), 1)

    def test_every_panel_is_checked_without_cross_panel_collisions(self):
        doc = document([item("single")])
        doc["body"]["fields"]["panels#6213"]["value"] += document([item("a"), item("b")])["body"]["fields"]["panels#6213"]["value"]
        findings = preflight.inspect_panel_overlaps(doc)
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].path.startswith("artifact/panels[1]"))

    def test_panel_visibility_is_inherited(self):
        doc = document([item("a"), item("b")])
        panel = doc["body"]["fields"]["panels#6213"]["value"][0]["Object"]
        condition(doc, panel, "false")
        self.assertEqual(preflight.inspect_panel_overlaps(doc), [])

    def test_object_references_resolve_and_cycles_report_incomplete_coverage(self):
        doc = document([item("a"), item("b")])
        panel = doc["body"]["fields"]["panels#6213"]["value"][0]["Object"]
        root = panel["fields"]["root_item#6212"]["value"]
        panel["fields"]["owned_root"] = value(root, "Object")
        panel["fields"]["root_item#6212"] = value(3, "ObjectRef")
        self.assertEqual(len(preflight.inspect_panel_overlaps(doc)), 1)
        root["fields"]["items#6221"]["value"] = [{"ObjectRef": 3}]
        self.assertEqual(preflight.inspect_panel_overlaps(doc)[0].rule, "PANEL006")

    def test_unsupported_or_invalid_rectangle_cannot_report_clean_coverage(self):
        a = item("a")
        for change in ("class", "width"):
            invalid = copy.deepcopy(a)
            layout = invalid["fields"]["layout_settings#6226"]["value"]
            if change == "class":
                layout["class_id"] = 99999
            else:
                layout["fields"]["width#6217"] = value(-1, "Int16")
            self.assertEqual(self.findings([invalid])[0].rule, "PANEL006")


class VisibilityTests(unittest.TestCase):
    def test_supported_disjoint_conditions(self):
        cases = [
            ["BAND==0", "BAND==1"],
            ["MODE==0", "MODE>=1 && MODE<=3"],
            ["MODE==4", "MODE>=1 && MODE<=3"],
            ["MODE==0 || MODE==4", "MODE>=1 && MODE<=3"],
            ["!(BAND==0 || BAND==1)", "BAND==1"],
            ["!(X<2 && Y>3)", "X<2 && Y>3"],
            ["X==0.25", "X!=.25"], ["X<0", "X>=0"],
            ["false"], ["!true"], ["0"], ["X>2 && X<=2"],
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertFalse(preflight.visibility_can_coexist(case))

    def test_possible_overlap_and_unsupported_syntax_remain_visible(self):
        cases = [
            [], ["true"], ["1"], ["BAND==0", "OTHER==1"],
            ["X<=2", "X>=2"], ["X>0", "X<1"], ["X!=0", "X!=1"],
            ["X==0 || X==1", "X==1"], ["X==0 || X==1 && Y==1", "Y==2"],
            ["X==Y"], ["X + 1 == 2"], ["X==0 garbage"], ["("],
            ["__import__('os').system('bad')"], ["X==1e9999"],
            ["X==1 && " * 1000 + "true"],
        ]
        for case in cases:
            with self.subTest(case=str(case)[:100]):
                self.assertTrue(preflight.visibility_can_coexist(case))

    def test_condition_expansion_is_bounded(self):
        expression = " && ".join(f"(X{i}==0 || X{i}==1)" for i in range(7))
        self.assertIsNone(preflight.visibility_clauses(expression))
        self.assertTrue(preflight.visibility_can_coexist([expression]))
        self.assertIsNone(preflight.visibility_clauses(None))


if __name__ == "__main__":
    unittest.main()
