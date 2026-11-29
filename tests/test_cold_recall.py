"""Synthetic regressions for the shared lifetime/initialization checks and gate."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from cold_recall_support import ColdRecallTestMixin, COLD_START_TIMESTAMP

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import cold_recall_preflight as gate


class SyntheticAdapter:
    """Original host-owned JSON state, independent of any Bitwig format."""

    def __init__(self, *, event_only=False, silent=False, mutable=False):
        self.event_only, self.silent, self.mutable = event_only, silent, mutable
        self.lifecycle = []

    def create(self):
        self.lifecycle.append("create")
        return {"points": [0.0], "cursor": 0}

    def prepare(self, instance):
        instance.update(points=[0.25, 0.75, 0.5] if not self.silent else [0.0], cursor=0)

    def save(self, instance):
        payload = json.dumps(instance["points"]).encode()
        return bytearray(payload) if self.mutable else payload

    def restore(self, instance, payload, *, timestamp):
        if not self.event_only or timestamp >= 0:
            instance.update(points=json.loads(payload), cursor=0)

    def observe(self, instance):
        points, cursor = instance["points"], instance["cursor"]
        trace = [points[(cursor + index) % len(points)] for index in range(8)]
        instance["cursor"] += len(trace)
        return trace

    def close(self, instance):
        self.lifecycle.append("close")
        instance.clear()


def scenario_type(adapter):
    class Scenarios(ColdRecallTestMixin, unittest.TestCase):
        def make_recall_adapter(self):
            return adapter
    return Scenarios


class ColdRecallHarnessTests(unittest.TestCase):
    def execute(self, adapter, method="test_cold_recall_initial_values"):
        result = unittest.TestResult()
        scenario_type(adapter)(method).run(result)
        return result

    def test_nonzero_state_survives_disposal_before_destination_creation(self):
        adapter = SyntheticAdapter()
        result = self.execute(adapter)
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        self.assertEqual(adapter.lifecycle, ["create", "close", "create", "close"])

    def test_event_only_restore_passes_warm_delivery_but_fails_cold_values(self):
        self.assertTrue(self.execute(SyntheticAdapter(event_only=True),
                                    "test_cold_recall_runtime_values").wasSuccessful())
        failed = self.execute(SyntheticAdapter(event_only=True))
        self.assertEqual(len(failed.failures), 1)
        self.assertIn("Recall output differs", failed.failures[0][1])

    def test_zero_fixture_cannot_claim_recall_success(self):
        failed = self.execute(SyntheticAdapter(silent=True))
        self.assertEqual(len(failed.failures), 1)
        self.assertIn("zero output", failed.failures[0][1])

    def test_mutable_memory_cannot_cross_the_lifetime_boundary(self):
        failed = self.execute(SyntheticAdapter(mutable=True))
        self.assertEqual(len(failed.failures), 1)
        self.assertIn("immutable bytes", failed.failures[0][1])

    def test_reusing_one_runtime_is_rejected(self):
        class ReusedAdapter(SyntheticAdapter):
            instance = {}

            def create(self):
                self.instance.update(points=[0.0], cursor=0)
                return self.instance

        failed = self.execute(ReusedAdapter(), "test_cold_recall_independent_instances")
        self.assertEqual(len(failed.failures), 1)
        self.assertIn("separate runtime objects", failed.failures[0][1])

    def test_partial_scenario_suite_and_skips_do_not_pass_the_gate(self):
        cls = scenario_type(SyntheticAdapter())
        partial = unittest.TestSuite([cls("test_cold_recall_initial_values")])
        skipped = unittest.defaultTestLoader.loadTestsFromTestCase(unittest.skip("no compiler")(cls))
        for suite in (partial, skipped):
            with mock.patch.object(unittest.defaultTestLoader, "discover", return_value=suite), \
                    contextlib.redirect_stderr(io.StringIO()):
                report = gate.run_suite("test_fixture.py")
            self.assertFalse(report["success"])

    def test_complete_shared_suite_passes(self):
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(scenario_type(SyntheticAdapter()))
        with mock.patch.object(unittest.defaultTestLoader, "discover", return_value=suite), \
                contextlib.redirect_stderr(io.StringIO()):
            report = gate.run_suite("test_fixture.py")
        self.assertTrue(report["success"])
        self.assertEqual(report["coldRecallCases"], 3)

    def test_expected_failures_are_not_successful_recall(self):
        class BrokenAdapter(SyntheticAdapter):
            def create(self):
                raise RuntimeError("unavailable DSP")

        cls = unittest.expectedFailure(scenario_type(BrokenAdapter()))
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(cls)
        with mock.patch.object(unittest.defaultTestLoader, "discover", return_value=suite), \
                contextlib.redirect_stderr(io.StringIO()):
            report = gate.run_suite("test_fixture.py")
        self.assertFalse(report["success"])
        self.assertEqual(report["expectedFailures"], 3)


class ColdRecallGateTests(unittest.TestCase):
    def test_missing_inputs_and_unsafe_test_paths_fail_without_launching(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(gate.subprocess, "run") as run:
            folder = Path(temporary)
            for name, inputs in (("../test_escape.py", folder / "inputs.json"),
                                 ("test_fixture.py", None), ("test_fixture.py", folder / "inputs.json")):
                self.assertEqual(gate.run_check(name, folder, inputs).status, "fail")
            run.assert_not_called()

    def test_malformed_or_skipped_subprocess_reports_cannot_turn_green(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "tests").mkdir()
            (root / "tests/test_fixture.py").touch()
            (root / "0.ll").touch()
            for report in ([], {"success": True}, {"success": True, "completeSharedCoverage": True,
                            "testsRun": 3, "coldRecallCases": 3, "skipped": 1}):
                result = subprocess.CompletedProcess([], 0, json.dumps(report), "")
                with mock.patch.object(gate, "ROOT", root), \
                        mock.patch.object(gate.subprocess, "run", return_value=result):
                    check = gate.run_check("test_fixture.py", root, root / "inputs.json")
                self.assertEqual(check.status, "fail")

    def test_all_source_document_surfaces_propagate_cold_recall_failure(self):
        import compiler_profiles
        import device_preflight as device
        import modulator_preflight as source

        for surface in ("device", "modulator", "grid-module"):
            with self.subTest(surface=surface), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                project = {"surface": surface, "sources": {"nitro": []}, "target": {},
                           "preflight": {"coldRecallTest": "test_fixture.py", "dspTest": "test_fixture.py"},
                           "adapter": {"argv": ["python", "{compilerInputs}"]}}
                inputs = {"profileId": "windows-x86_64-bitwig-6.1.7"}
                with mock.patch.object(compiler_profiles, "validate_inputs", return_value=(inputs, {})), \
                        mock.patch.object(compiler_profiles, "require_target"), \
                        mock.patch.object(device, "semantic_check", return_value=(device.Check("LLVM", "pass", "ok"), [])), \
                        mock.patch.object(gate, "run_check", return_value=gate.Check("cold", "fail", "lost state")) as cold, \
                        mock.patch.object(source, "grid_dsp_check") as duplicate:
                    checks, findings = source.nitro_findings(project, folder, folder / "inputs.json", folder)
                cold.assert_called_once()
                duplicate.assert_not_called()
                self.assertIn("RECALL002", [finding.rule for finding in findings])
                self.assertIn("fail", [check.status for check in checks])

    def test_modulator_without_compiler_cannot_skip_declared_recall(self):
        import modulator_preflight as source

        with tempfile.TemporaryDirectory() as temporary:
            project = {"surface": "modulator", "sources": {"nitro": []},
                       "preflight": {"coldRecallTest": "test_fixture.py"}}
            _, findings = source.nitro_findings(project, Path(temporary), None, Path(temporary))
        self.assertIn("RECALL002", [finding.rule for finding in findings])

    def test_hybrid_device_cannot_skip_recall_when_compilation_is_blocked(self):
        import compiler_profiles
        import device_preflight as device
        import project_contracts

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "core.nitro").touch()
            project = {"projectId": "synthetic-cold-recall", "sources": {"nitro": ["core.nitro"]},
                       "preflight": {"profile": device.EFFECT_613_PROFILE, "coldRecallTest": "test_fixture.py"}}
            inputs = {"profileId": "windows-x86_64-bitwig-6.1.3"}
            problem = device.Finding("error", "SYNTHETIC", "compile blocked", "core.nitro")
            with mock.patch.object(device, "ROOT", folder), \
                    mock.patch.object(project_contracts, "load", return_value=project), \
                    mock.patch.object(device, "validate_profile_config", return_value=[]), \
                    mock.patch.object(device, "require_hash"), \
                    mock.patch.object(compiler_profiles, "validate_inputs", return_value=(inputs, {})), \
                    mock.patch.object(compiler_profiles, "require_target"), \
                    mock.patch.object(compiler_profiles, "document_parser", return_value=(folder / "codec", "hash")), \
                    mock.patch.object(device, "lint_nitro_source", return_value=[problem]):
                report = device.preflight(folder, compiler_inputs=folder / "inputs.json")
        self.assertEqual(report["status"], "fail")
        self.assertIn("RECALL002", [finding["rule"] for finding in report["findings"]])

    def test_hybrid_device_passes_verified_ir_to_the_shared_runner(self):
        import compiler_profiles
        import device_preflight as device
        import project_contracts

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "core.nitro").touch()
            project = {"projectId": "synthetic-cold-recall", "sources": {"nitro": ["core.nitro"]},
                       "target": {}, "preflight": {"profile": device.EFFECT_613_PROFILE,
                                                     "coldRecallTest": "test_fixture.py"}}
            inputs = {"profileId": "windows-x86_64-bitwig-6.1.3"}
            with mock.patch.object(device, "ROOT", folder), \
                    mock.patch.object(project_contracts, "load", return_value=project), \
                    mock.patch.object(device, "validate_profile_config", return_value=[]), \
                    mock.patch.object(device, "require_hash"), \
                    mock.patch.object(device, "lint_nitro_source", return_value=[]), \
                    mock.patch.object(compiler_profiles, "validate_inputs", return_value=(inputs, {})), \
                    mock.patch.object(compiler_profiles, "require_target"), \
                    mock.patch.object(compiler_profiles, "document_parser", return_value=(folder / "codec", "hash")), \
                    mock.patch.object(compiler_profiles, "compile_source",
                                      side_effect=lambda source, output, inputs: output.write_bytes(b"synthetic AST")), \
                    mock.patch.object(device, "semantic_check", return_value=(device.Check("LLVM", "pass", "ok"), [])) as semantic, \
                    mock.patch.object(gate, "run_check", return_value=gate.Check("cold", "pass", "ok")) as cold, \
                    mock.patch.object(device, "build_command", side_effect=RuntimeError("stop before artifact build")):
                with self.assertRaisesRegex(RuntimeError, "stop before artifact build"):
                    device.preflight(folder, compiler_inputs=folder / "inputs.json")
            self.assertTrue(semantic.call_args.kwargs["verify_llvm"])
            llvm_directory = semantic.call_args.kwargs["llvm_output"]
            cold.assert_called_once_with("test_fixture.py", llvm_directory, folder / "inputs.json")
