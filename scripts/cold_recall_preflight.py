"""Run declared cold-recall suites against verified, exact-version DSP IR."""

from __future__ import annotations

from dataclasses import dataclass
import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Check:
    name: str
    status: str
    detail: str


def run_check(test_name, llvm_directory: Path, compiler_inputs: Path | None,
              poly_directory: Path | None = None) -> Check:
    name = "Cold-recall regression tests"
    if not isinstance(test_name, str) or not re.fullmatch(r"test_[A-Za-z0-9_]+\.py", test_name):
        return Check(name, "fail", "preflight.coldRecallTest must name a test_*.py file in tests/.")
    if compiler_inputs is None or not (llvm_directory / "0.ll").is_file():
        return Check(name, "fail", "Cold recall requires exact-version compiler inputs and verified LLVM output.")
    if not (ROOT / "tests" / test_name).is_file():
        return Check(name, "fail", f"Missing tests/{test_name}")
    env = os.environ | {
        "BITWIG_PREFLIGHT_LLVM_DIR": str(llvm_directory.resolve()),
        "BITWIG_PREFLIGHT_COMPILER_INPUTS": str(compiler_inputs.resolve()),
    }
    env.pop("BITWIG_PREFLIGHT_POLY_LLVM_DIR", None)
    if poly_directory is not None:
        env["BITWIG_PREFLIGHT_POLY_LLVM_DIR"] = str(poly_directory.resolve())
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), test_name],
                                cwd=ROOT, env=env, capture_output=True, encoding="utf-8",
                                errors="replace", timeout=90)
        report = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        return Check(name, "fail", f"{test_name} could not complete: {error}")
    valid_report = (isinstance(report, dict) and report.get("success") is True
                    and report.get("completeSharedCoverage") is True
                    and type(report.get("testsRun")) is int and report["testsRun"] >= 3
                    and type(report.get("coldRecallCases")) is int and report["coldRecallCases"] >= 3
                    and report.get("skipped") == 0 and report.get("expectedFailures") == 0)
    if result.returncode != 0 or not valid_report:
        return Check(name, "fail", f"{test_name}: {report}\n{result.stderr[-1800:]}")
    return Check(name, "pass", f"{report['testsRun']} tests; {report['coldRecallCases']} shared cold-recall "
                 "scenarios; source instances disposed before restore; no skipped tests")


def run_suite(test_name: str) -> dict:
    """Discover actual shared scenarios; an unrelated green suite is insufficient."""
    import unittest

    sys.path.insert(0, str(ROOT / "tests"))
    from cold_recall_support import ColdRecallTestMixin

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern=test_name)

    def cases(item):
        if isinstance(item, unittest.TestSuite):
            for child in item:
                yield from cases(child)
        else:
            yield item

    coverage = {}
    for case in cases(suite):
        if isinstance(case, ColdRecallTestMixin):
            coverage.setdefault(type(case), set()).add(case._testMethodName)
    required = ColdRecallTestMixin.required_cold_recall_tests
    complete = bool(coverage) and all(required <= methods for methods in coverage.values())
    result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
    return {"success": complete and result.wasSuccessful() and not result.skipped and not result.expectedFailures,
            "testsRun": result.testsRun, "coldRecallCases": sum(len(required & methods)
                                                                  for methods in coverage.values()),
            "completeSharedCoverage": complete, "skipped": len(result.skipped),
            "expectedFailures": len(result.expectedFailures)}


if __name__ == "__main__":
    # Workspace builders and codec probes may print; reserve stdout for JSON.
    with contextlib.redirect_stdout(sys.stderr):
        report = run_suite(sys.argv[1])
    print(json.dumps(report))
    raise SystemExit(0 if report["success"] else 1)
