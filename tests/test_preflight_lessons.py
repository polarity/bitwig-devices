"""Preflight rules learned from the Prism host tests on Bitwig 6.1.3 (2026-11-10).

Every fixture is original and synthetic; no extracted device content is used.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from tests.test_device_preflight import ROOT, preflight as p

sys.path.insert(0, str(ROOT / "scripts"))

COMPILER_INPUTS = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"
GRID_COMPILER_INPUTS = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json"

KEYED = """import "keysig";
component keyed
{
   KeySignature ksig;
   value_inport i32 ksig_hash = 0%s
   audio_outport f32 out;
   process
   {
      out = 0.0;
   }
}
"""


def lint(source: str) -> list:
    with tempfile.TemporaryDirectory(prefix="preflight-lessons-") as temporary:
        path = Path(temporary) / "keyed.nitro"
        path.write_text(source, encoding="utf-8")
        return p.lint_nitro_source(path, {})


class KeySignatureRule(unittest.TestCase):
    def test_hash_inport_without_set_from_hash_is_rejected(self):
        findings = lint(KEYED % ";")
        self.assertIn("NITRO023", [item.rule for item in findings])

    def test_handler_with_set_from_hash_is_accepted(self):
        source = KEYED % "\n   {\n      ksig.setFromHash(ksig_hash);\n   }"
        self.assertNotIn("NITRO023", [item.rule for item in lint(source)])

    def test_prism_core_fills_its_key(self):
        project = json.loads((ROOT / "devices/prism/bitwig-project.json").read_text(encoding="utf-8"))
        component = project["preflight"]["nitroComponents"][0]
        config = project["preflight"] | {"recallSafety": component["recallSafety"]}
        findings = p.lint_nitro_source(ROOT / "components/prism/prism_core.nitro", config)
        self.assertEqual(findings, [])


class MultiCoreRule(unittest.TestCase):
    def write(self, folder: Path, name: str, text: str) -> Path:
        path = folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_distinct_cores_warn_and_identical_sources_do_not(self):
        with tempfile.TemporaryDirectory(prefix="preflight-cores-") as temporary:
            folder = Path(temporary)
            first = self.write(folder, "a.nitro", "component a { process {} }\n")
            second = self.write(folder, "b.nitro", "component b { process {} }\n")
            copy = self.write(folder, "c.nitro", first.read_text(encoding="utf-8"))
            warned = p.multi_core_findings([first, second], folder / "bitwig-project.json")
            self.assertEqual([(item.severity, item.rule) for item in warned], [("warning", "NITRO024")])
            self.assertEqual(p.multi_core_findings([first, copy], folder / "bitwig-project.json"), [])
            self.assertEqual(p.multi_core_findings([first], folder / "bitwig-project.json"), [])


class GridPolyphonyGate(unittest.TestCase):
    def test_polyphonic_modulator_failure_blocks_after_passing_mono_compile(self):
        import modulator_preflight as gate
        import compiler_profiles

        project = {"surface": "modulator", "sources": {"nitro": []}, "target": {},
                   "preflight": {"requirePolyphonic": True},
                   "adapter": {"argv": ["python", "{compilerInputs}"]}}
        inputs = {"profileId": "windows-x86_64-bitwig-6.1.7"}
        results = [(p.Check("mono", "pass", "accepted"), []), (p.Check("poly", "fail", "rejected"), [])]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with mock.patch.object(compiler_profiles, "validate_inputs", return_value=(inputs, {})), \
                    mock.patch.object(compiler_profiles, "require_target"), \
                    mock.patch.object(p, "semantic_check", side_effect=results) as semantic:
                _, findings = gate.nitro_findings(project, folder, folder / "inputs.json", folder)
        self.assertEqual(2, semantic.call_count)
        self.assertTrue(semantic.call_args.kwargs["polyphonic"])
        self.assertEqual(1024, semantic.call_args.kwargs["block_size"])
        self.assertIn("MOD004", [finding.rule for finding in findings])

    def test_polyphonic_compile_failure_blocks_a_grid_after_a_passing_mono_compile(self):
        import modulator_preflight as grid
        import compiler_profiles

        project = {"surface": "grid-module", "sources": {"nitro": []}, "target": {}, "preflight": {}}
        inputs = {"profileId": "windows-x86_64-bitwig-6.1.7"}
        results = [
            (p.Check("mono", "pass", "accepted"), []),
            (p.Check("poly", "fail", "rejected"), []),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with mock.patch.object(compiler_profiles, "validate_inputs", return_value=(inputs, {})), \
                    mock.patch.object(compiler_profiles, "require_target"), \
                    mock.patch.object(p, "semantic_check", side_effect=results) as semantic:
                checks, findings = grid.nitro_findings(project, folder, folder / "inputs.json", folder)
        self.assertEqual(2, semantic.call_count)
        self.assertTrue(semantic.call_args.kwargs["polyphonic"])
        self.assertEqual(1024, semantic.call_args.kwargs["block_size"])
        self.assertTrue(semantic.call_args.kwargs["verify_llvm"])
        self.assertTrue(any(check.name == "poly" and check.status == "fail" for check in checks))
        self.assertIn("GRID001", [finding.rule for finding in findings])


@unittest.skipUnless(GRID_COMPILER_INPUTS.is_file() and shutil.which("javac")
                     and importlib.util.find_spec("llvmlite"),
                     "needs the local 6.1.7 compiler inputs, javac and LLVM verifier")
class GridPolyphonicSemanticProbe(unittest.TestCase):
    def test_polyphonic_specialization_checks_code_removed_from_the_mono_kernel(self):
        import compiler_profiles

        inputs, _ = compiler_profiles.validate_inputs(GRID_COMPILER_INPUTS)
        with tempfile.TemporaryDirectory(prefix="preflight-grid-poly-") as temporary:
            folder = Path(temporary)
            source = folder / "poly_only.nitro"
            source.write_text(
                "component PolyOnly { audio_outport f32 output; "
                "process { if (EC.ispoly) { output = missing_poly_value; } "
                "else { output = 0.0; } } }", encoding="utf-8")
            mono, mono_findings = p.semantic_check([source], inputs, folder, verify_llvm=True)
            poly, poly_findings = p.semantic_check(
                [source], inputs, folder, verify_llvm=True, polyphonic=True, block_size=1024)
        self.assertEqual((mono.status, mono_findings), ("pass", []))
        self.assertEqual("fail", poly.status)
        self.assertTrue(any("missing_poly_value" in finding.message for finding in poly_findings))


class ChooserTitleRule(unittest.TestCase):
    @staticmethod
    def document(title: str) -> dict:
        popup = {"class_id": 1714, "fields": {"title#6241": {"type": "String", "value": title}}}
        return {"body": {"class_id": 151, "fields": {
            "items#6221": {"type": "ObjectList", "value": [{"Object": popup}]},
        }}}

    def test_titled_popup_warns(self):
        findings = p.inspect_chooser_titles(self.document("RATE"))
        self.assertEqual([(item.severity, item.rule) for item in findings], [("warning", "PANEL015")])

    def test_untitled_popup_is_clean(self):
        self.assertEqual(p.inspect_chooser_titles(self.document("")), [])


@unittest.skipUnless(COMPILER_INPUTS.is_file() and shutil.which("javac"),
                     "needs the local 6.1.3 compiler inputs and javac")
class SemanticProbe(unittest.TestCase):
    def test_bitwig_front_end_rejects_undeclared_names_and_accepts_prism(self):
        inputs = json.loads(COMPILER_INPUTS.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="preflight-semantic-") as temporary:
            folder = Path(temporary)
            broken = folder / "broken.nitro"
            broken.write_text(
                "component broken {\n   i32 count = 1;\n   value_outport i32 value = 1;\n"
                "   event_inport void roll {\n      count = count + missing_name;\n"
                "      send value count;\n   }\n   process {}\n}\n",
                encoding="utf-8",
            )
            check, findings = p.semantic_check(
                [ROOT / "components/prism/prism_core.nitro", broken], inputs, folder)
        self.assertEqual(check.status, "fail")
        self.assertEqual([item.rule for item in findings], ["NITRO025"])
        self.assertIn("missing_name", findings[0].message)
        self.assertTrue(findings[0].path.endswith("broken.nitro"))

    def test_host_context_assertions_only_warn(self):
        # Orbit loads in Bitwig, but its channel assertion needs the host's
        # port context, which the probe does not model.
        inputs = json.loads(COMPILER_INPUTS.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="preflight-semantic-") as temporary:
            check, findings = p.semantic_check(
                [ROOT / "components/orbit/orbit_v1.nitro", ROOT / "devices/normalizer/gain_clipper.nitro"],
                inputs, Path(temporary))
        self.assertEqual(check.status, "warning")
        self.assertEqual([(item.severity, item.rule) for item in findings], [("warning", "NITRO027")])

    @unittest.skipUnless(importlib.util.find_spec("llvmlite"), "needs the LLVM preflight verifier")
    def test_llvm_rejects_vector_reference_arithmetic_that_passes_semantics(self):
        inputs = json.loads(COMPILER_INPUTS.read_text(encoding="utf-8-sig"))
        fx4 = ROOT / "devices/multiband-fx-4"
        with tempfile.TemporaryDirectory(prefix="preflight-llvm-") as temporary:
            folder = Path(temporary)
            broken = folder / "vector_reference.nitro"
            broken.write_text(
                """component vector_reference
{
    audio_inport f32<2> signal;
    audio_outport f32<2> out;
    f32<2> previous = 0.0;

    f32<2> difference(f32<2> input, f32<2>& history)
    {
        return input - history;
    }

    process
    {
        out = difference(signal, previous);
        previous = signal;
    }
}
""",
                encoding="utf-8",
            )
            semantic, findings = p.semantic_check([broken], inputs, folder)
            self.assertEqual((semantic.status, findings), ("pass", []))
            check, findings = p.semantic_check(
                [fx4 / "crossover.nitro", broken, fx4 / "sum.nitro"], inputs, folder, verify_llvm=True,
            )
        self.assertEqual(check.status, "fail")
        self.assertIn("verified LLVM IR for 2 source(s)", check.detail)
        self.assertEqual([(item.severity, item.rule) for item in findings], [("error", "NITRO028")])
        self.assertIn("expected '<2 x float>'", findings[0].message)
        self.assertTrue(findings[0].path.endswith("vector_reference.nitro"))

    def test_fx4_builder_rejects_decimal_controls_wired_to_value_inputs(self):
        from scripts import compiler_profiles

        fx4 = importlib.import_module("devices.multiband-fx-4.build")
        with tempfile.TemporaryDirectory(prefix="preflight-fx4-abi-") as temporary:
            folder = Path(temporary)
            source = fx4.HERE / "crossover.nitro"
            broken = folder / "wrong_parameter_family.nitro"
            text = source.read_text(encoding="utf-8")
            for _, _, name, *_ in fx4.SPLITS:
                text = text.replace(f"audio_inport f32 {name}", f"value_inport f32 {name}")
            broken.write_text(text, encoding="utf-8")
            binary_path = folder / "source.nitrobin"

            def compile_source(path):
                compiler_profiles.compile_source(path, binary_path, COMPILER_INPUTS)
                return binary_path.read_bytes()

            summer = compile_source(fx4.HERE / "sum.nitro")
            dry_sum = compile_source(fx4.HERE / "dry_sum.nitro")
            good = (compile_source(source), summer, dry_sum)
            fx4.validate(fx4.create_document(*good), good)
            bad = (compile_source(broken), summer, dry_sum)
            with self.assertRaisesRegex(ValueError, r"ABI010: .*class 289.*expected kind 1") as raised:
                fx4.validate(fx4.create_document(*bad), bad)
            self.assertEqual(str(raised.exception).count("ABI010"), 3)


if __name__ == "__main__":
    unittest.main()
