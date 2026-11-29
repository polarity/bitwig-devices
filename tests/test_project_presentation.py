"""Every device project carries the presentation metadata used by package catalogs."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import project_contracts  # noqa: E402
SURFACE_TYPES = {"modulator": {"modulator"}, "grid-module": {"grid-module"}}
DEVICE_TYPES = {"instrument", "audio-fx", "note-fx", "note-generator"}


def projects() -> list[Path]:
    return sorted(
        path
        for folder in ("devices", "modulators", "grid-modules")
        for path in (ROOT / folder).glob("*/bitwig-project.json")
    )


class ProjectPresentationTests(unittest.TestCase):
    def test_projects_validate_against_schema(self) -> None:
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is installed in the repository .venv")
        schema = json.loads((ROOT / "schemas" / "bitwig-project.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for path in projects():
            with self.subTest(project=path.parent.name):
                errors = [error.message for error in validator.iter_errors(json.loads(path.read_text(encoding="utf-8")))]
                self.assertEqual([], errors)
        # Validate overlays as the complete contracts they resolve to.
        overlay_names = {*project_contracts.PLATFORM_CONTRACTS.values(),
                         *project_contracts.VERSION_CONTRACTS.values()}
        overlays = (path for name in overlay_names for path in ROOT.glob(f"*/*/{name}"))
        for path in sorted(overlays):
            with self.subTest(overlay=path.parent.name):
                merged = project_contracts.load(path)
                self.assertEqual([], [error.message for error in validator.iter_errors(merged)])

    def test_presentation_type_preview_and_provenance(self) -> None:
        found = projects()
        self.assertGreaterEqual(len(found), 11)
        for path in found:
            project = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(project=path.parent.name):
                presentation = project["presentation"]
                self.assertIn(presentation["type"], SURFACE_TYPES.get(project["surface"], DEVICE_TYPES))
                self.assertTrue(project["identity"]["category"].strip())
                preview = presentation.get("preview")
                if preview is None:
                    continue
                image = path.parent / preview["path"]
                data = image.read_bytes()
                self.assertEqual(b"\x89PNG\r\n\x1a\n", data[:8])
                self.assertLessEqual(len(data), 2 * 1024 * 1024)
                receipt = json.loads((image.parent / "provenance.json").read_text(encoding="utf-8"))
                self.assertEqual(preview["kind"], receipt["kind"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), receipt["pngSha256"])


if __name__ == "__main__":
    unittest.main()
