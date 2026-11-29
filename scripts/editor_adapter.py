#!/usr/bin/env python3
"""Run the reviewed project-owned builders for portable device workspaces."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any


REPOSITORY = Path(__file__).resolve().parents[1]
if str(REPOSITORY) not in sys.path:
    sys.path.insert(0, str(REPOSITORY))


def load_module(path: Path, name: str) -> ModuleType:
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"cannot load builder: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(path.parent))


# projectId -> (builder file, report key holding the artifact hash).
BUILDERS = {
    "polarity.normalizer": ("build_hybrid.py", "sha256"),
    "polarity.halftime": ("build_hybrid.py", "artifact_sha256"),
    "polarity.orbit": ("build.py", "artifact_sha256"),
    "polarity.shard": ("build_hybrid.py", "sha256"),
    "polarity.ott": ("build.py", "artifact_sha256"),
    "polarity.prism": ("build.py", "artifact_sha256"),
    "polarity.rivet": ("build_source.py", "artifact_sha256"),
}


def run(workspace: Path, output: Path, *, compiler_inputs: Path | None = None,
        project_file: Path | None = None) -> dict[str, Any]:
    if project_file and project_file.resolve().parent != workspace.resolve():
        raise ValueError("project file must be in the device workspace")
    contracts = load_module(REPOSITORY / "scripts/project_contracts.py", "adapter_project_contracts")
    project = contracts.load(project_file or workspace / "bitwig-project.json")  # resolves overlays
    project_id = project["projectId"]
    if project_id not in BUILDERS:
        raise ValueError(
            f"No reviewed headless builder for {project_id}; "
            "configure a project-owned builder instead"
        )
    if not compiler_inputs:
        raise ValueError(f"{project['name']} requires explicit --compiler-inputs; no installed-JAR fallback")
    builder_file, hash_key = BUILDERS[project_id]
    slug = project_id.removeprefix("polarity.").replace("-", "_")
    profiles = load_module(REPOSITORY / "scripts/compiler_profiles.py", f"{slug}_adapter_profiles")
    _, profile = profiles.validate_inputs(compiler_inputs)
    profiles.require_target(profile, project["target"])
    builder = load_module(workspace / builder_file, f"{slug}_editor_builder")
    output.parent.mkdir(parents=True, exist_ok=True)
    # The builder writes its artifact and intermediate files into a folder. Use
    # a temporary one so the only document left behind is `output` itself.
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=output.parent) as staging:
        report = builder.build_candidate(Path(staging), compiler_inputs=compiler_inputs)
        # The builder names its artifact after the device, as output.path does.
        payload = (Path(staging) / Path(project["output"]["path"]).name).read_bytes()
    output.write_bytes(payload)
    return {
        "output": str(output),
        "bytes": len(payload),
        "sha256": report[hash_key],
        "preview": f"incomplete; {builder_file} and the workspace shader own the authoritative panel",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compiler-inputs", type=Path)
    parser.add_argument("--project-file", type=Path, help="same-workspace platform contract")
    args = parser.parse_args()
    print(json.dumps(run(args.workspace.resolve(), args.output.resolve(), compiler_inputs=args.compiler_inputs,
                         project_file=args.project_file), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
