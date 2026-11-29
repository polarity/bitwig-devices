#!/usr/bin/env python3
"""Report whether every device and modulator workspace is complete.

One read-only pass over `devices/`, `modulators/` and `grid-modules/` answers
two questions for each workspace:

* source: does the tracked workspace carry everything the shared process
  needs — manifest, identity, presentation metadata and preview, a declared
  preflight, an adapter the preflight can drive, and registered sources?
* build: is the ignored build output complete and consistent — artifact,
  a preflight pass for exactly that artifact and matching experiment evidence?

Source findings are errors and fail the command. Build findings are warnings,
because build output is local and absent in a fresh checkout; pass
`--require-builds` to fail on them before an export or host session.
`--require-packages` also checks legacy Extension Manager packages.
Nothing is built, packaged, deleted or launched.

Build output is checked for one platform, by default this machine. A workspace
without a contract for that platform is listed but not checked. Platform
overlays are described in scripts/project_contracts.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import project_contracts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SURFACES = ("devices", "modulators", "grid-modules")
SOURCE_DOCUMENT_PROFILE = "source-document"  # see scripts/modulator_preflight.py


def workspaces(root: Path = ROOT) -> list[Path]:
    """Folders that are experiments: they hold a manifest or an experiment record."""
    return sorted(path for surface in SURFACES for path in (root / surface).glob("*")
                  if (path / "bitwig-project.json").is_file() or (path / "experiment.json").is_file())


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def source_findings(workspace: Path) -> list[str]:
    """Problems in the tracked workspace. An empty list means the contract holds."""
    findings = [f"{name} is missing" for name in ("README.md", "experiment.json")
                if not (workspace / name).is_file()]
    manifest = workspace / "bitwig-project.json"
    if not manifest.is_file():
        return findings
    project = read_json(manifest)
    identity = project.get("identity", {})
    presentation = project.get("presentation", {})
    for label, value in (("identity.uuid", identity.get("uuid")), ("identity.creator", identity.get("creator")),
                         ("identity.category", identity.get("category")),
                         ("presentation.type", presentation.get("type")),
                         ("presentation.description", presentation.get("description")),
                         ("output.path", project.get("output", {}).get("path")),
                         ("output.libraryPath", project.get("output", {}).get("libraryPath"))):
        if not (isinstance(value, str) and value.strip()):
            findings.append(f"{label} is missing")
    preview = presentation.get("preview")
    if not preview:
        findings.append("presentation.preview is missing; run scripts/device_preview.py or set-device-preview.py")
    else:
        image = workspace / preview["path"]
        if not image.is_file():
            findings.append(f"preview file is missing: {preview['path']}")
        elif not (image.parent / "provenance.json").is_file():
            findings.append("preview has no provenance.json")
    preflight = project.get("preflight")
    if project.get("surface") != "modulator" and not (isinstance(preflight, dict) and preflight.get("profile")):
        findings.append("no preflight profile declared; the offline gate cannot run")
    adapter = project.get("adapter", {})
    if adapter.get("type") != "external-builder" or "{output}" not in " ".join(adapter.get("argv", [])):
        findings.append("adapter is not an external-builder that writes {output}; the preflight cannot build it")
    sources = project.get("sources", {})
    for kind in ("nitro", "sksl"):
        findings.extend(f"sources.{kind} names a missing file: {relative}"
                        for relative in sources.get(kind, []) if not (workspace / relative).is_file())
    for key in ("panel", "graph", "help"):
        if key in sources and not (workspace / sources[key]).is_file():
            findings.append(f"sources.{key} names a missing file: {sources[key]}")
    registered = set(sources.get("sksl", []))
    findings.extend(f"shader is not registered in sources.sksl: {shader.name}"
                    for shader in sorted(workspace.glob("*.sksl")) if shader.name not in registered)
    overlays = set(project_contracts.PLATFORM_CONTRACTS.values()) | set(project_contracts.VERSION_CONTRACTS.values())
    for name in sorted(overlays):
        if (workspace / name).is_file():
            try:
                merged = project_contracts.load(workspace / name)
            except (OSError, ValueError) as error:
                findings.append(f"platform contract is invalid: {error}")
                continue
            if "extends" not in read_json(workspace / name):
                findings.append(f"{name} is a full copy; make it an overlay with \"extends\" so it cannot drift")
            if merged["output"]["path"] == project.get("output", {}).get("path"):
                findings.append(f"{name} writes the same output.path as the main manifest")
    return findings


def duplicate_findings(found: list[Path]) -> dict[Path, list[str]]:
    """UUIDs and project IDs must be unique across the repository."""
    owners: dict[tuple[str, str], list[Path]] = {}
    for workspace in found:
        manifest = workspace / "bitwig-project.json"
        if manifest.is_file():
            project = read_json(manifest)
            owners.setdefault(("projectId", project.get("projectId")), []).append(workspace)
            owners.setdefault(("identity.uuid", project.get("identity", {}).get("uuid")), []).append(workspace)
    result: dict[Path, list[str]] = {}
    for (label, value), paths in owners.items():
        if len(paths) > 1:
            for path in paths:
                others = ", ".join(other.name for other in paths if other != path)
                result.setdefault(path, []).append(f"{label} {value} is also used by {others}")
    return result


def preflight_results(root: Path = ROOT) -> dict[tuple[str, str], dict[str, dict]]:
    """(platform, Bitwig version) -> folder name -> last offline-matrix row."""
    results: dict[tuple[str, str], dict[str, dict]] = {}
    for summary in sorted((root / "build/offline-device-matrix").glob("*/summary.json")):
        report = read_json(summary)
        target = (report["platform"], report["version"])
        results.setdefault(target, {}).update({row["device"]: row for row in report["results"]})
    return results


def build_findings(workspace: Path, matrix: dict[tuple[str, str], dict[str, dict]],
                   platform: str | None = None, *, version: str | None = None,
                   require_packages: bool = False) -> list[str]:
    """Gaps in the local build output of a workspace for one platform."""
    project = project_contracts.load_for(workspace, platform or project_contracts.host_platform(), version)
    if project is None or (version and project["target"]["bitwigVersion"] != version):
        return []
    artifact = workspace / project["output"]["path"]
    if not artifact.is_file():
        return [f"not built: {project['output']['path']} is missing"]
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    findings = []
    if relative_help := project.get("sources", {}).get("help"):
        source_help = workspace / relative_help
        built_help = project_contracts.help_resource_path(artifact)
        if not built_help.is_file() or not source_help.is_file() or source_help.read_bytes() != built_help.read_bytes():
            findings.append("live help sidecar is missing or differs from the declared help source")
    target = project["target"]
    row = matrix.get((target["platform"], target["bitwigVersion"]), {}).get(workspace.name)
    if row is None:
        findings.append("no offline-matrix result; run scripts/offline-device-matrix.py")
    elif row["status"] != "pass":
        findings.append(f"last offline preflight did not pass ({row['status']})")
    elif row["artifactSha256"] != digest:
        findings.append("artifact differs from the one the last preflight passed; rebuild or rerun the matrix")
    record = workspace / "experiment.json"
    current = (read_json(record).get("current") or {}) if record.is_file() else {}
    profile_id = f"{target['platform']}-bitwig-{target['bitwigVersion']}"
    gates = [current.get("offlineGate") or {}, *current.get("additionalOfflineGates", [])]
    if any(gate.get("profileId") == profile_id and gate.get("artifactSha256") != digest for gate in gates):
        findings.append("experiment.json records another artifact in its current block; update it")
    if require_packages:
        findings.extend(package_findings(workspace, artifact, digest, project["presentation"]))
    return findings


def package_findings(workspace: Path, artifact: Path, digest: str, project_presentation: dict) -> list[str]:
    """Check the legacy Extension Manager output on explicit request."""
    findings = []
    package = artifact.with_suffix(".bwpack")
    if not package.is_file():
        findings.append(f"no package: run scripts/package-device.py {workspace.parent.name}/{workspace.name}")
    else:
        try:
            with zipfile.ZipFile(package) as archive:
                packed = json.loads(archive.read("manifest.json"))["projects"][0]
        except (OSError, KeyError, IndexError, ValueError, zipfile.BadZipFile):
            packed = None
        if packed is None:
            findings.append("package manifest is unreadable")
        else:
            presentation = packed.get("presentation") or {}
            if packed.get("artifactSha256") != digest:
                findings.append("package is stale: it contains a different artifact; repackage")
            if not presentation.get("type"):
                findings.append("package carries no presentation metadata; repackage")
            elif project_presentation.get("preview") and not presentation.get("preview"):
                findings.append("package carries no preview; repackage")
            if not packed.get("compatiblePatchProfiles"):
                findings.append("package lists no compatible patch profile; it cannot be applied")
    # A package beside an artifact of the same name belongs to that artifact (a probe build).
    leftovers = [path for path in (workspace / "build").rglob("*.bwpack")
                 if not any(path.with_suffix(suffix).is_file() for suffix in (".bwdevice", ".bwmodulator"))]
    if leftovers:
        findings.append(f"{len(leftovers)} superseded package file(s) under build/")
    return findings


def collect(root: Path = ROOT, platform: str | None = None, *, version: str | None = None,
            require_packages: bool = False) -> list[dict]:
    platform = platform or project_contracts.host_platform()
    found = workspaces(root)
    duplicates = duplicate_findings(found)
    matrix = preflight_results(root)
    rows = []
    for workspace in found:
        has_manifest = (workspace / "bitwig-project.json").is_file()
        project = project_contracts.load_for(workspace, platform, version) if has_manifest else None
        matches = project is not None and (version is None or project["target"]["bitwigVersion"] == version)
        rows.append({
            "workspace": workspace.relative_to(root).as_posix(),
            "packageable": has_manifest,
            "platformContract": matches,
            "source": source_findings(workspace) + duplicates.get(workspace, []),
            "build": build_findings(workspace, matrix, platform, version=version,
                                    require_packages=require_packages) if matches else [],
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--require-builds", action="store_true",
                        help="also fail on missing builds or mismatched offline evidence")
    parser.add_argument("--require-packages", action="store_true",
                        help="require valid builds and legacy Extension Manager packages")
    parser.add_argument("--json", action="store_true", help="print the findings as JSON")
    parser.add_argument("--platform", default=project_contracts.host_platform(),
                        help="platform whose build output is checked; default is this machine")
    parser.add_argument("--version", help="check builds for this exact Bitwig version")
    args = parser.parse_args()
    rows = collect(platform=args.platform, version=args.version, require_packages=args.require_packages)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            state = "ok" if not row["source"] and not row["build"] else "attention"
            note = "" if row["packageable"] else " (research workspace without a project manifest)"
            if row["packageable"] and not row["platformContract"]:
                target = f"{args.platform} {args.version}" if args.version else args.platform
                note = f" (no contract for {target}; build output not checked)"
            print(f"[{state}] {row['workspace']}{note}")
            for finding in row["source"]:
                print(f"    error   {finding}")
            for finding in row["build"]:
                print(f"    build   {finding}")
        errors = sum(len(row["source"]) for row in rows)
        gaps = sum(len(row["build"]) for row in rows)
        print(f"Workspace status for {args.platform}: {len(rows)} workspace(s), {errors} source error(s), "
              f"{gaps} build finding(s).")
    require_builds = args.require_builds or args.require_packages
    failed = any(row["source"] or (require_builds and row["build"]) for row in rows)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
