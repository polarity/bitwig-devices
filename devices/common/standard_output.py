"""Write a built artifact to the one place its manifest declares.

Builders produce a folder with the artifact and intermediate files. Run from
the command line without `--out`, a builder goes through `build_to_manifest`:
it builds in a temporary folder and leaves only the artifact at the
`output.path` of the workspace contract for the target platform. That is the
same file `scripts/build-device.py` writes, so a device is always found at
`<workspace>/build/windows-6.1.3/<Name>.bwdevice` (or the platform's own folder).
"""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def _scripts():
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import compiler_profiles
    import project_contracts
    return compiler_profiles, project_contracts


def manifest_output(workspace: Path, compiler_inputs: Path | None = None) -> Path:
    """The artifact path the workspace declares for the target platform."""
    compiler_profiles, project_contracts = _scripts()
    if compiler_inputs is None:
        platform = project_contracts.host_platform()
    else:
        _, profile = compiler_profiles.validate_inputs(Path(compiler_inputs))
        platform = profile["platform"]
    project = project_contracts.load_for(workspace, platform)
    if project is None:
        raise SystemExit(f"{Path(workspace).name} has no project contract for {platform}")
    return (Path(workspace) / project["output"]["path"]).resolve()


def staged(output: Path):
    """A temporary staging folder beside `output`; removed when the block ends."""
    output.parent.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=".staging-", dir=output.parent)


def build_to_manifest(workspace: Path, build_candidate, compiler_inputs: Path, **options) -> dict:
    """Run a folder-based builder and keep only the artifact, at the manifest path."""
    output = manifest_output(workspace, compiler_inputs)
    with staged(output) as staging:
        report = dict(build_candidate(Path(staging), compiler_inputs=compiler_inputs, **options))
        shutil.copyfile(Path(staging) / output.name, output)
    # Paths inside the removed staging folder would mislead; report the real one.
    report = {key: value for key, value in report.items()
              if not (isinstance(value, str) and ".staging-" in value)}
    report["artifact"] = str(output)
    return report
