#!/usr/bin/env python3
"""Build a project to the artifact path its contract declares.

Runs the project's own builder exactly as the offline preflight does and
writes the result to `output.path`, where `workspace_status.py` checks it
before export. The platform and Bitwig version follow the compiler inputs.

The builds are deterministic, so the artifact has the hash the preflight
reported for the same sources. Building is not a preflight: run
`offline-device-matrix.py` as the gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compiler_profiles  # noqa: E402
import project_contracts  # noqa: E402


def build_command(project: dict, workspace: Path, contract: Path, output: Path, compiler_inputs: Path) -> list[str]:
    adapter = project.get("adapter", {})
    if adapter.get("type") != "external-builder" or not adapter.get("argv"):
        raise ValueError("the project needs an external-builder adapter")
    command = [token.replace("{workspace}", str(workspace)).replace("{output}", str(output))
               .replace("{compilerInputs}", str(compiler_inputs))
               for token in adapter["argv"]]
    if command[0].lower() in {"python", "python.exe", "py"}:
        command[0] = sys.executable
    # Legacy modulators build Python ASTs; text-compiled modulators opt in with
    # {compilerInputs} in their adapter instead of receiving implicit arguments.
    if project.get("surface") != "modulator":
        command += ["--compiler-inputs", str(compiler_inputs)]
        if contract.name != project_contracts.MANIFEST:
            command += ["--project-file", str(contract)]
    return command


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("projects", nargs="+", help="project folders such as devices/rivet")
    parser.add_argument("--compiler-inputs", type=Path, required=True)
    args = parser.parse_args()
    inputs_path = args.compiler_inputs.resolve()
    _, profile = compiler_profiles.validate_inputs(inputs_path)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), environment.get("PYTHONPATH"))))
    failed = False
    for folder in args.projects:
        workspace = (ROOT / folder).resolve() if not Path(folder).is_absolute() else Path(folder)
        contract = project_contracts.contract_path(workspace, profile["platform"], profile["version"])
        if contract is None:
            print(f"{workspace.name}: no project contract for {profile['platform']}", file=sys.stderr)
            failed = True
            continue
        project = project_contracts.load(contract)
        compiler_profiles.require_target(profile, project["target"])
        output = (workspace / project["output"]["path"]).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(build_command(project, workspace, contract, output, inputs_path),
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=environment)
        if done.returncode != 0 or not output.is_file():
            print(f"{workspace.name}: build failed\n{(done.stderr or done.stdout).strip()[-1500:]}", file=sys.stderr)
            failed = True
            continue
        print(json.dumps({"project": workspace.name, "platform": profile["platform"],
                          "artifact": str(output.relative_to(ROOT)),
                          "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
