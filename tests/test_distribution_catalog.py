"""Publication regressions: README prose does not populate launcher cards."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import distribution_catalog as catalog


ROW = "| [Audio Buffer](Bitwig-6.1.7/Audio%20Buffer.bwmodule) | Grid module | Records stereo audio. | [Preview](previews/audio-buffer.png) |\n"
PATHS = {"Bitwig-6.1.7/Audio Buffer.bwmodule", "previews/audio-buffer.png"}


class CatalogTests(unittest.TestCase):
    def test_prose_is_not_launcher_metadata(self):
        findings = catalog.catalog_findings("[Audio Buffer](file) records stereo audio.\n", PATHS)
        self.assertEqual(len(findings), 1)
        self.assertIn("missing launcher-readable", findings[0])

    def test_all_three_artifact_kinds_and_shared_build_metadata(self):
        paths = PATHS | {"Bitwig-6.1.8/Audio Buffer.bwmodule",
                         "Bitwig-6.1.7/Chord Arp.bwdevice", "previews/chord-arp.png",
                         "Bitwig-6.1.7/Gesture Loop.bwmodulator", "previews/gesture-loop.png"}
        readme = ROW + "| [Chord Arp](file) | Note FX | Arpeggiates chords. | panel |\n" + \
            "| [Gesture Loop](file) | Modulator | Loops gestures. | panel |\n"
        self.assertEqual(catalog.catalog_findings(readme, paths), [])

    def test_blank_description_missing_column_and_name_mismatch_fail(self):
        for row in (ROW.replace("Records stereo audio.", " "),
                    "| [Audio Buffer](file) | Grid module | Records stereo audio.\n",
                    ROW.replace("[Audio Buffer]", "[Audio buffer]")):
            with self.subTest(row=row):
                self.assertTrue(catalog.catalog_findings(row, PATHS))

    def test_missing_preview_and_duplicate_metadata_fail(self):
        self.assertIn("missing launcher preview", catalog.catalog_findings(ROW, PATHS - {"previews/audio-buffer.png"})[0])
        self.assertIn("duplicate", catalog.catalog_findings(ROW + ROW, PATHS)[0])

    def test_no_published_builds_fails(self):
        self.assertTrue(catalog.catalog_findings(ROW, {"build/Audio Buffer.bwmodule"}))

    def test_pre_push_deletions_and_multiple_updates(self):
        sha = "a" * 40
        self.assertEqual(catalog.pushed_revisions([
            f"refs/heads/main {sha} refs/heads/main {'b' * 40}",
            f"refs/tags/v1 {sha} refs/tags/v1 {'0' * 40}",
            f"(delete) {'0' * 40} refs/heads/old {'b' * 40}"]), [sha])
        with self.assertRaises(ValueError):
            catalog.pushed_revisions(["broken"])


class HookIntegrationTests(unittest.TestCase):
    def test_hook_blocks_bad_commit_even_when_worktree_is_fixed(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary) / "distribution"
            remote = Path(temporary) / "remote.git"
            repository.mkdir()
            catalog.git(repository, "init")
            catalog.git(repository, "config", "user.email", "fixture@example.invalid")
            catalog.git(repository, "config", "user.name", "Catalog fixture")
            catalog.git(repository, "config", "core.hooksPath", ".git/hooks")
            with self.assertRaisesRegex(ValueError, "core.hooksPath"):
                catalog.install_hook(repository)
            catalog.git(repository, "config", "--unset", "core.hooksPath")
            for path in PATHS:
                target = repository / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"synthetic")
            readme = repository / "README.md"
            readme.write_text("Audio Buffer records stereo audio.\n", encoding="utf-8")
            catalog.git(repository, "add", ".")
            catalog.git(repository, "commit", "-m", "Missing launcher metadata")
            bad_commit = catalog.git(repository, "rev-parse", "HEAD").decode().strip()
            readme.write_text(ROW, encoding="utf-8")
            self.assertEqual(catalog.check(repository), [])
            self.assertTrue(catalog.check(repository, bad_commit))
            hook = repository / ".git/hooks/pre-push"
            hook.write_text("#!/bin/sh\n# Existing unrelated hook\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "preserved"):
                catalog.install_hook(repository)
            self.assertIn("Existing unrelated", hook.read_text(encoding="utf-8"))
            hook.unlink()
            catalog.install_hook(repository)
            catalog.git(repository, "init", "--bare", str(remote))
            # Local bare repository only: exercises Git's real hook invocation.
            failed = subprocess.run(["git", "-C", str(repository), "push", str(remote), "HEAD:refs/heads/main"],
                                    capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("missing launcher-readable", failed.stderr)
            catalog.git(repository, "add", "README.md")
            catalog.git(repository, "commit", "-m", "Add launcher metadata")
            catalog.git(repository, "push", str(remote), "HEAD:refs/heads/main")
            self.assertEqual(catalog.check(repository, "HEAD"), [])


if __name__ == "__main__":
    unittest.main()
