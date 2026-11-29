#!/usr/bin/env python3
"""Run the offline preflight of every project workspace for one exact compiler profile.

The workspace list is read from the `bitwig-project.json` manifests under
`devices/`, `modulators/` and `grid-modules/`. Workspaces for other platforms
or versions are skipped. A matching workspace without a preflight fails.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import compiler_profiles
import modulator_preflight
import project_contracts


ROOT = Path(__file__).resolve().parents[1]
SKIPPED = {"skipped-no-platform-contract", "skipped-no-version-contract"}


def workspaces() -> dict[str, Path]:
    """Folder name -> workspace, for every tracked project manifest."""
    found = {}
    for surface in ("devices", "modulators", "grid-modules"):
        for manifest in sorted((ROOT / surface).glob("*/bitwig-project.json")):
            found[manifest.parent.name] = manifest.parent
    return found


def gate_for(project: dict) -> tuple[str, str, str] | None:
    """(gate name, script, hash pattern) for a manifest, or None without a preflight."""
    if modulator_preflight.uses_this_gate(project):
        name = "modulator-preflight" if project.get("surface") == "modulator" else "source-document-preflight"
        return name, "modulator_preflight.py", r"Deterministic build: SHA-256 ([0-9a-f]{64})"
    if isinstance(project.get("preflight"), dict):
        return "device-preflight", "device_preflight.py", r"Deterministic adapter build: SHA-256 ([0-9a-f]{64})"
    return None


def main() -> int:
    projects = workspaces()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    parser.add_argument("--only", choices=sorted(projects), nargs="+")
    args = parser.parse_args()
    inputs_path = args.compiler_inputs.resolve()
    inputs, profile = compiler_profiles.validate_inputs(inputs_path)
    selected = args.only or list(projects)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), environment.get("PYTHONPATH"))))
    output = ROOT / "build/offline-device-matrix" / inputs["profileId"]
    output.mkdir(parents=True, exist_ok=True)
    results = []

    def record(device: str, gate: str, status: str, artifact_hash: str | None, log: Path | None) -> None:
        results.append({"device": device, "gate": gate, "status": status, "artifactSha256": artifact_hash,
                        "log": str(log.relative_to(ROOT)) if log else None})
        print(f"{device}: {status}" + (f" {artifact_hash}" if artifact_hash else ""), flush=True)

    def execute(device: str, command: list[str]) -> tuple[subprocess.CompletedProcess, Path]:
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                   encoding="utf-8", env=environment)
        log = output / f"{device}.log"
        log.write_text(completed.stdout + completed.stderr, encoding="utf-8")
        return completed, log

    for device in selected:
        workspace = projects[device]
        contract = project_contracts.contract_path(workspace, profile["platform"], profile["version"])
        if contract is None:
            record(device, "none", "skipped-no-platform-contract", None, None)
            continue
        project = project_contracts.load(contract)
        if project["target"]["bitwigVersion"] != profile["version"]:
            record(device, "none", "skipped-no-version-contract", None, None)
            continue
        gate = gate_for(project)
        if gate is None:
            record(device, "none", "fail-no-preflight-declared", None, None)
            continue
        name, script, pattern = gate
        completed, log = execute(device, [sys.executable, str(ROOT / "scripts" / script), str(workspace),
                                          "--project-file", str(contract), "--compiler-inputs", str(inputs_path)])
        match = re.search(pattern, completed.stdout)
        status = "pass" if completed.returncode == 0 and "Preflight result: PASS" in completed.stdout else "fail"
        record(device, name, status, match.group(1) if match else None, log)
    summary = output / "summary.json"
    merged = results
    if args.only and summary.is_file():
        # A partial run also drops rows for workspaces that have been removed.
        fresh = {item["device"]: item for item in results}
        previous = json.loads(summary.read_text(encoding="utf-8")).get("results", [])
        merged = [fresh.pop(item["device"], item) for item in previous
                  if item["device"] in projects] + list(fresh.values())
    report = {"schemaVersion": 1, "profileId": inputs["profileId"], "version": profile["version"],
              "platform": profile["platform"], "scope": "offline-preflight-only", "results": merged}
    summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if all(item["status"] == "pass" or item["status"] in SKIPPED for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
