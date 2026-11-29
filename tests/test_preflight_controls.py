"""Original synthetic controls; no extracted device fixture."""
import copy
import unittest

from tests.test_device_preflight import preflight as p


def val(value, kind="Byte"):
    return {"type": kind, "value": value}


def obj(cid, fields):
    return {"class_id": cid, "fields": fields}


def fixture():
    value_type = obj(9990, {k: val(v) for k, v in {
        "domain#294": 0, "min#292": 0, "max#293": 1, "default_value#891": 0.5,
    }.items()})
    atom = obj(289, {"preset_identifier#701": val("GAIN", "String"), "value_type#702": val(value_type, "Object")})
    widget = obj(1687, {"data_model#6220": val(2, "ObjectRef"), "attribute_id#11012": val(255),
                        "knob_size#6223": val(2), "is_visible#6309": val(True, "Bool"),
                        "is_enabled#6310": val(True, "Bool")})
    doc = {"body": obj(151, {"children#173": val([{"Object": atom}, {"Object": widget}], "ObjectList")})}
    contract = {"schema": 1, "shaderRole": "backdrop-and-trigger-flash", "controls": [
        {"parameter": "GAIN", "widgetClass": 1687, "knobSize": 2,
         "drawOwners": ["native"], "inputOwner": "native", "gestures": ["drag", "reset"], "defaultNormalized": 0.5},
    ]}
    return doc, contract, widget, atom


class ControlContracts(unittest.TestCase):
    def test_artifact_identity_cannot_be_supplied_only_by_project_json(self):
        doc = {"body": obj(151, {"device_UUID#385": val("original", "String")}),
               "metadata": {"fields": {"device_uuid": val("original", "String")}}}
        project = {"identity": {"uuid": "original"}}
        self.assertEqual(p.inspect_artifact_identity(doc, project), [])
        project["identity"]["uuid"] = "different"
        self.assertEqual(p.inspect_artifact_identity(doc, project)[0].rule, "DOC002")
        project["identity"]["uuid"] = "original"
        doc["metadata"]["fields"]["device_uuid"]["value"] = "stale"
        self.assertEqual(p.inspect_artifact_identity(doc, project)[0].rule, "DOC002")

    def test_default_attribute_255_and_explicit_712_are_valid(self):
        doc, contract, widget, _ = fixture()
        for attribute in (255, 712):
            widget["fields"]["attribute_id#11012"] = val(attribute, "Int16")
            self.assertEqual(p.inspect_decimal_controls(doc), [])
            self.assertEqual(p.inspect_control_contract(doc, contract), [])

    def test_invalid_and_unresolved_decimal_bindings(self):
        doc, _, widget, _ = fixture()
        widget["fields"]["attribute_id#11012"] = val(457, "Int16")
        self.assertEqual(p.inspect_decimal_controls(doc)[0].rule, "PANEL012")
        widget["fields"]["data_model#6220"] = val(900, "ObjectRef")
        self.assertEqual(p.inspect_decimal_controls(doc)[0].severity, "error")

    def test_missing_contract_is_warning_not_offline_failure(self):
        doc, _, _, _ = fixture()
        self.assertEqual(p.inspect_control_contract(doc, None)[0].severity, "warning")

    def test_indexed_contract_uses_item_ids_and_requires_all_states(self):
        doc, contract, widget, atom = fixture()
        atom["class_id"] = 180
        atom["fields"]["value_type#702"] = val(obj(9991, {
            "default_value#6958": val(2),
            "items#393": val([{"Object": obj(9992, {"id#650": val(i)})} for i in (7, 2, 11)], "ObjectList"),
        }), "Object")
        widget["class_id"] = 1712
        widget["fields"]["attribute_id#11012"] = val(457, "Int16")
        spec = contract["controls"][0]
        spec.update(widgetClass=1712, gestures=["select"], statesNormalized=[0, 0.5, 1])
        self.assertEqual(p.inspect_control_contract(doc, contract), [])
        spec["statesNormalized"] = [0, 1]
        self.assertEqual(p.inspect_control_contract(doc, contract)[0].rule, "PANEL014")

    def test_paint_and_input_ownership_default_and_size_regressions(self):
        for key, bad in (("drawOwners", ["native", "shader"]), ("drawOwners", ["shader"]),
                         ("inputOwner", "shader"), ("widgetClass", 1712), ("knobSize", 0),
                         ("defaultNormalized", 0.7), ("defaultNormalized", float("nan")),
                         ("gestures", [])):
            with self.subTest(key=key, bad=bad):
                doc, contract, _, _ = fixture()
                contract["controls"][0][key] = bad
                self.assertEqual(p.inspect_control_contract(doc, contract)[0].rule, "PANEL014")

    def test_missing_duplicate_hidden_or_disabled_widget_fails(self):
        for mutation in ("missing", "duplicate", "hidden", "disabled", "wrong-atom"):
            with self.subTest(mutation=mutation):
                doc, contract, widget, atom = fixture()
                children = doc["body"]["fields"]["children#173"]["value"]
                if mutation == "missing": children.pop()
                elif mutation == "duplicate": children.append({"Object": copy.deepcopy(widget)})
                elif mutation == "wrong-atom": atom["class_id"] = 180
                else: widget["fields"]["is_visible#6309" if mutation == "hidden" else "is_enabled#6310"] = val(False, "Bool")
                self.assertTrue(p.inspect_control_contract(doc, contract))

    def test_extra_parameter_and_malformed_contract_fail(self):
        doc, contract, _, atom = fixture()
        atom2 = copy.deepcopy(atom)
        atom2["fields"]["preset_identifier#701"] = val("OTHER", "String")
        doc["body"]["fields"]["children#173"]["value"].append({"Object": atom2})
        self.assertTrue(p.inspect_control_contract(doc, contract))
        for invalid in ({}, [], {"schema": 1, "shaderRole": "backdrop-and-trigger-flash", "controls": [None]}):
            self.assertEqual(p.inspect_control_contract(doc, invalid)[0].severity, "error")

    def test_orbit_generated_artifact_contract_when_available(self):
        import json
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        import subprocess
        project = json.loads((root / "devices/orbit/bitwig-project.json").read_text())
        # Read the artifact at the manifest's output path, not a stray copy.
        artifact = root / "devices/orbit" / project["output"]["path"]
        codec = root / "tools/document_codec/target/release" / (
            "bwmodule-parser.exe" if __import__("os").name == "nt" else "bwmodule-parser")
        if not artifact.exists() or not codec.exists():
            self.skipTest("built Orbit artifact or local document codec unavailable")
        contract = project["preflight"]["controlContract"]
        doc = json.loads(subprocess.run([str(codec), "to-json", str(artifact)], capture_output=True,
                                        text=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(p.inspect_decimal_controls(doc), [])
        self.assertEqual(p.inspect_control_contract(doc, contract), [])
