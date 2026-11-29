"""Synthetic regressions for Rivet-derived host contracts; no licensed fixtures."""
from __future__ import annotations

import unittest

from tests.test_device_preflight import preflight


def field(kind, value):
    return {"type": kind, "value": value}


def obj(class_id, **fields):
    return {"class_id": class_id, "fields": fields}


def indexed_fixture(widget_class=1712, target_class=180, inline=False):
    item = obj(258, **{"icon#9823": field("String", ""), "name#651": field("String", "Off")})
    target = obj(target_class, **{"value_type#702": field("Object", obj(155, **{
        "items#393": field("ObjectList", [{"Object": item}]),
    }))})
    style = "label_style#6262" if widget_class == 1714 else "label_style#6257"
    widget = obj(widget_class, **{
        "data_model#6220": field("Object", target) if inline else field("ObjectRef", 2),
        "attribute_id#11012": field("Int16", 457),
        style: field("Byte", 0),
    })
    children = [{"Object": widget}] if inline else [{"Object": target}, {"Object": widget}]
    document = {"body": obj(151, **{"children#173": field("ObjectList", children)})}
    return document, widget, item


class IndexedBindingTests(unittest.TestCase):
    def test_valid_indexed_widgets_inline_and_referenced(self):
        for widget_class in (1712, 1714):
            for inline in (False, True):
                with self.subTest(widget_class=widget_class, inline=inline):
                    document, _, _ = indexed_fixture(widget_class, inline=inline)
                    self.assertEqual(preflight.inspect_indexed_controls(document), [])

    def test_boolean_toggle_on_indexed_atom_fails_but_boolean_atom_is_unaffected(self):
        document, _, _ = indexed_fixture(1702)
        self.assertEqual([f.rule for f in preflight.inspect_indexed_controls(document)], ["PANEL007"])
        document, _, _ = indexed_fixture(1702, target_class=239)
        self.assertEqual(preflight.inspect_indexed_controls(document), [])

    def test_missing_or_wrong_indexed_attribute_fails(self):
        for attribute in (None, 999):
            document, widget, _ = indexed_fixture()
            if attribute is None:
                del widget["fields"]["attribute_id#11012"]
            else:
                widget["fields"]["attribute_id#11012"]["value"] = attribute
            self.assertEqual([f.rule for f in preflight.inspect_indexed_controls(document)], ["PANEL008"])

    def test_icon_only_empty_items_fail_for_both_widget_classes(self):
        for widget_class, style in ((1712, "label_style#6257"), (1714, "label_style#6262")):
            document, widget, item = indexed_fixture(widget_class)
            widget["fields"][style]["value"] = 1
            self.assertEqual([f.rule for f in preflight.inspect_indexed_controls(document)], ["PANEL009"])
            item["fields"]["icon#9823"]["value"] = "original-icon"
            self.assertEqual(preflight.inspect_indexed_controls(document), [])

    def test_missing_label_metadata_fails(self):
        document, widget, _ = indexed_fixture()
        del widget["fields"]["label_style#6257"]
        self.assertEqual([f.rule for f in preflight.inspect_indexed_controls(document)], ["PANEL010"])


if __name__ == "__main__":
    unittest.main()
