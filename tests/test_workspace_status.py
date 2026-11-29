"""Every workspace follows the same source contract; build gaps are detected."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import modulator_preflight  # noqa: E402
import project_contracts  # noqa: E402
import workspace_status as status  # noqa: E402

WINDOWS = "windows-x86_64"
MAC = "macos-arm64"
OVERLAY = {"extends": "bitwig-project.json",
           "target": {"bitwigVersion": "6.1.3", "platform": MAC},
           "output": {"path": "build/macos-6.1.3/Sample.bwdevice", "libraryPath": "My Devices/Sample.bwdevice"}}


def load_matrix():
    specification = importlib.util.spec_from_file_location(
        "offline_device_matrix", ROOT / "scripts/offline-device-matrix.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def write_workspace(root: Path, **overrides) -> Path:
    workspace = root / "devices" / "sample"
    (workspace / "presentation").mkdir(parents=True)
    (workspace / "README.md").write_text("# Sample\n", encoding="utf-8")
    (workspace / "experiment.json").write_text("{}", encoding="utf-8")
    (workspace / "core.nitro").write_text("component sample {}\n", encoding="utf-8")
    (workspace / "presentation/preview.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (workspace / "presentation/provenance.json").write_text("{}", encoding="utf-8")
    project = {
        "schemaVersion": 1, "projectId": "polarity.sample", "name": "Sample", "surface": "device",
        "target": {"bitwigVersion": "6.1.3", "platform": "windows-x86_64"},
        "identity": {"uuid": "00000000-0000-5000-8000-000000000001", "creator": "Polarity", "category": "Audio FX"},
        "presentation": {"type": "audio-fx", "description": "A synthetic workspace used by the status tests.",
                         "preview": {"path": "presentation/preview.png", "kind": "panel-preview"}},
        "sources": {"nitro": ["core.nitro"]},
        "adapter": {"type": "external-builder", "argv": ["python", "{workspace}/build.py", "--output", "{output}"]},
        "output": {"path": "build/windows-6.1.3/Sample.bwdevice", "libraryPath": "My Devices/Sample.bwdevice"},
        "preflight": {"profile": "bitwig-6.1.3-hybrid"},
    } | overrides
    (workspace / "bitwig-project.json").write_text(json.dumps(project), encoding="utf-8")
    return workspace


def write_package(workspace: Path, artifact_sha256: str, presentation: dict | None, profiles: list[str]) -> None:
    project = {"artifactSha256": artifact_sha256, "compatiblePatchProfiles": profiles}
    if presentation:
        project["presentation"] = presentation
    with zipfile.ZipFile(workspace / "build/windows-6.1.3/Sample.bwpack", "w") as archive:
        archive.writestr("manifest.json", json.dumps({"version": "0.1.0-dev.20260101.1", "projects": [project]}))


class RepositoryContractTests(unittest.TestCase):
    def test_every_tracked_workspace_meets_the_source_contract(self) -> None:
        rows = status.collect()
        self.assertGreaterEqual(len(rows), 12)
        self.assertEqual({}, {row["workspace"]: row["source"] for row in rows if row["source"]})

    def test_every_manifest_selects_a_matrix_gate(self) -> None:
        matrix = load_matrix()
        projects = matrix.workspaces()
        self.assertGreaterEqual(len(projects), 11)
        for name, workspace in projects.items():
            with self.subTest(workspace=name):
                project = json.loads((workspace / "bitwig-project.json").read_text(encoding="utf-8"))
                self.assertIsNotNone(matrix.gate_for(project))

    def test_source_document_profile_selects_the_generic_gate(self) -> None:
        matrix = load_matrix()
        container = {"surface": "device", "preflight": {"profile": modulator_preflight.SOURCE_DOCUMENT_PROFILE}}
        self.assertEqual("source-document-preflight", matrix.gate_for(container)[0])
        self.assertEqual("modulator-preflight", matrix.gate_for({"surface": "modulator"})[0])
        self.assertEqual("device-preflight", matrix.gate_for(
            {"surface": "device", "preflight": {"profile": "bitwig-6.1.3-hybrid"}})[0])
        self.assertIsNone(matrix.gate_for({"surface": "device"}))


class SourceFindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_complete_workspace_has_no_findings(self) -> None:
        self.assertEqual([], status.source_findings(write_workspace(self.root)))

    def test_missing_preview_preflight_and_output_token_are_reported(self) -> None:
        workspace = write_workspace(
            self.root, preflight=None,
            presentation={"type": "audio-fx", "description": "A synthetic workspace used by the status tests."},
            adapter={"type": "external-builder", "argv": ["python", "build.py"]})
        findings = "\n".join(status.source_findings(workspace))
        self.assertIn("presentation.preview is missing", findings)
        self.assertIn("no preflight profile declared", findings)
        self.assertIn("writes {output}", findings)

    def test_unregistered_shader_and_missing_source_are_reported(self) -> None:
        workspace = write_workspace(self.root, sources={"nitro": ["absent.nitro"]})
        (workspace / "panel.sksl").write_text("half4 main(float2 p) { return half4(0); }\n", encoding="utf-8")
        findings = "\n".join(status.source_findings(workspace))
        self.assertIn("shader is not registered in sources.sksl: panel.sksl", findings)
        self.assertIn("sources.nitro names a missing file: absent.nitro", findings)

    def test_platform_overlay_must_extend_and_use_its_own_output(self) -> None:
        workspace = write_workspace(self.root)
        overlay = workspace / "bitwig-project.macos-6.1.3.json"
        overlay.write_text(json.dumps(OVERLAY), encoding="utf-8")
        self.assertEqual([], status.source_findings(workspace))
        overlay.write_text((workspace / "bitwig-project.json").read_text(encoding="utf-8"), encoding="utf-8")
        findings = "\n".join(status.source_findings(workspace))
        self.assertIn("is a full copy", findings)
        self.assertIn("same output.path", findings)
        overlay.write_text(json.dumps(OVERLAY | {"preflight": {}}), encoding="utf-8")
        self.assertIn("platform contract is invalid", "\n".join(status.source_findings(workspace)))

    def test_duplicate_uuid_is_reported_for_both_workspaces(self) -> None:
        first = write_workspace(self.root)
        second = self.root / "devices" / "copy"
        second.mkdir()
        (second / "bitwig-project.json").write_text(
            (first / "bitwig-project.json").read_text(encoding="utf-8"), encoding="utf-8")
        duplicates = status.duplicate_findings([first, second])
        self.assertEqual({first, second}, set(duplicates))


class ProjectContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = write_workspace(Path(self.temporary.name))
        self.overlay = self.workspace / "bitwig-project.macos-6.1.3.json"

    def test_overlay_inherits_everything_but_target_and_output(self) -> None:
        self.overlay.write_text(json.dumps(OVERLAY), encoding="utf-8")
        main = project_contracts.load(self.workspace / "bitwig-project.json")
        mac = project_contracts.load(self.overlay)
        self.assertEqual(MAC, mac["target"]["platform"])
        self.assertEqual("build/macos-6.1.3/Sample.bwdevice", mac["output"]["path"])
        for key in ("projectId", "identity", "presentation", "sources", "adapter", "preflight"):
            self.assertEqual(main[key], mac[key])
        self.assertNotIn("extends", mac)

    def test_overlay_may_not_redefine_shared_content(self) -> None:
        self.overlay.write_text(json.dumps(OVERLAY | {"identity": {}}), encoding="utf-8")
        with self.assertRaises(ValueError):
            project_contracts.load(self.overlay)

    def test_windows_version_overlay_is_selected_only_for_that_version(self) -> None:
        overlay = self.workspace / "bitwig-project.windows-6.1.7.json"
        overlay.write_text(json.dumps({
            "extends": "bitwig-project.json",
            "target": {"bitwigVersion": "6.1.7", "platform": WINDOWS},
            "output": {"path": "build/windows-6.1.7/Sample.bwdevice", "libraryPath": "My Devices/Sample.bwdevice"},
        }), encoding="utf-8")
        manifest = self.workspace / "bitwig-project.json"
        self.assertEqual(manifest, project_contracts.contract_path(self.workspace, WINDOWS))
        self.assertEqual(manifest, project_contracts.contract_path(self.workspace, WINDOWS, "6.1.3"))
        self.assertEqual(overlay, project_contracts.contract_path(self.workspace, WINDOWS, "6.1.7"))
        self.assertEqual([], status.source_findings(self.workspace))

    def test_contract_path_follows_the_platform(self) -> None:
        manifest = self.workspace / "bitwig-project.json"
        self.assertEqual(manifest, project_contracts.contract_path(self.workspace, WINDOWS))
        self.assertIsNone(project_contracts.contract_path(self.workspace, MAC))
        self.overlay.write_text(json.dumps(OVERLAY), encoding="utf-8")
        self.assertEqual(self.overlay, project_contracts.contract_path(self.workspace, MAC))

    def test_every_tracked_overlay_resolves_to_a_distinct_output(self) -> None:
        overlays = sorted(ROOT.glob("*/*/bitwig-project.macos-6.1.3.json"))
        self.assertGreaterEqual(len(overlays), 8)
        for path in overlays:
            with self.subTest(workspace=path.parent.name):
                mac = project_contracts.load(path)
                main = project_contracts.load(path.parent / "bitwig-project.json")
                self.assertEqual(MAC, mac["target"]["platform"])
                self.assertNotEqual(main["output"]["path"], mac["output"]["path"])
                self.assertEqual(main["presentation"], mac["presentation"])


class BuildFindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = write_workspace(Path(self.temporary.name))
        self.artifact = self.workspace / "build/windows-6.1.3/Sample.bwdevice"
        self.presentation = {"type": "audio-fx", "preview": {"kind": "panel-preview"}}

    def build(self) -> str:
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_bytes(b"artifact")
        return hashlib.sha256(b"artifact").hexdigest()

    def matrix(self, digest: str, state: str = "pass", platform: str = WINDOWS) -> dict:
        return {(platform, "6.1.3"): {"sample": {"device": "sample", "status": state, "artifactSha256": digest}}}

    def test_matrix_reports_for_another_version_cannot_satisfy_the_build(self) -> None:
        digest = self.build()
        wrong_version = {(WINDOWS, "6.1.7"): self.matrix(digest)[(WINDOWS, "6.1.3")]}
        self.assertIn("no offline-matrix result",
                      "\n".join(status.build_findings(self.workspace, wrong_version, WINDOWS)))

    def test_each_platform_is_checked_against_its_own_artifact(self) -> None:
        digest = self.build()
        write_package(self.workspace, digest, self.presentation, ["profile"])
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS))
        # No Mac contract: nothing to check.
        self.assertEqual([], status.build_findings(self.workspace, {}, MAC))
        (self.workspace / "bitwig-project.macos-6.1.3.json").write_text(json.dumps(OVERLAY), encoding="utf-8")
        self.assertEqual(["not built: build/macos-6.1.3/Sample.bwdevice is missing"],
                         status.build_findings(self.workspace, {}, MAC))
        mac_artifact = self.workspace / "build/macos-6.1.3/Sample.bwdevice"
        mac_artifact.parent.mkdir(parents=True)
        mac_artifact.write_bytes(b"mac artifact")
        mac_digest = hashlib.sha256(b"mac artifact").hexdigest()
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(mac_digest, platform=MAC), MAC))
        # The Windows build is unaffected by the Mac output beside it.
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS))

    def test_unbuilt_workspace_reports_only_that(self) -> None:
        self.assertEqual(["not built: build/windows-6.1.3/Sample.bwdevice is missing"],
                         status.build_findings(self.workspace, {}, WINDOWS))

    def test_complete_build_has_no_findings(self) -> None:
        digest = self.build()
        write_package(self.workspace, digest, self.presentation, ["windows-x86_64-bitwig-6.1.3-observed"])
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS, require_packages=True))

    def test_stale_and_incomplete_package_is_reported(self) -> None:
        digest = self.build()
        write_package(self.workspace, "0" * 64, None, [])
        (self.artifact.parent / "Sample.previous.abc.bwpack").write_bytes(b"old")
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS))
        findings = "\n".join(status.build_findings(self.workspace, self.matrix(digest), WINDOWS, require_packages=True))
        for expected in ("package is stale", "no presentation metadata", "no compatible patch profile",
                         "1 superseded package file(s)"):
            self.assertIn(expected, findings)

    def test_artifact_must_be_the_one_the_preflight_passed(self) -> None:
        digest = self.build()
        write_package(self.workspace, digest, self.presentation, ["profile"])
        self.assertIn("artifact differs", "\n".join(status.build_findings(self.workspace, self.matrix("1" * 64), WINDOWS)))
        self.assertIn("did not pass", "\n".join(status.build_findings(self.workspace, self.matrix(digest, "fail"), WINDOWS)))
        self.assertIn("no offline-matrix result", "\n".join(status.build_findings(self.workspace, {}, WINDOWS)))

    def test_outdated_current_record_is_reported(self) -> None:
        digest = self.build()
        write_package(self.workspace, digest, self.presentation, ["profile"])
        record = {"current": {"offlineGate": {"profileId": "windows-x86_64-bitwig-6.1.3", "artifactSha256": "2" * 64}}}
        (self.workspace / "experiment.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(["experiment.json records another artifact in its current block; update it"],
                         status.build_findings(self.workspace, self.matrix(digest), WINDOWS))
        record["current"]["offlineGate"]["artifactSha256"] = digest
        (self.workspace / "experiment.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS))

    def test_built_artifact_without_package_passes_unless_legacy_check_is_requested(self) -> None:
        digest = self.build()
        self.assertEqual([], status.build_findings(self.workspace, self.matrix(digest), WINDOWS))
        self.assertEqual(["no package: run scripts/package-device.py devices/sample"],
                         status.build_findings(self.workspace, self.matrix(digest), WINDOWS, require_packages=True))


if __name__ == "__main__":
    unittest.main()
