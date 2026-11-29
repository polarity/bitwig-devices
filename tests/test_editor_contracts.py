"""Contract tests for workspaces whose builder reads panel and graph JSON."""

from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BuilderInputContractTests(unittest.TestCase):
    def test_declared_panel_and_graph_inputs_are_complete(self) -> None:
        # Only workspaces whose builder reads these files declare them.
        declaring = [
            path for surface in ("devices", "modulators")
            for path in sorted((ROOT / surface).glob("*/bitwig-project.json"))
            if {"panel", "graph"} & set(json.loads(path.read_text(encoding="utf-8"))["sources"])
        ]
        self.assertEqual(["gesture-loop"], [path.parent.name for path in declaring])
        for path in declaring:
            directory = path.parent
            with self.subTest(name=directory.name):
                project = json.loads(path.read_text(encoding="utf-8"))
                panel = json.loads((directory / project["sources"]["panel"]).read_text(encoding="utf-8"))
                graph = json.loads((directory / project["sources"]["graph"]).read_text(encoding="utf-8"))
                self.assertEqual("external-builder", project["adapter"]["type"])
                self.assertTrue(panel["items"])
                self.assertTrue(graph["components"])
                self.assertFalse(any("raw" in item for item in panel["items"]))

    def test_adapter_is_repository_owned(self) -> None:
        self.assertTrue((ROOT / "scripts" / "editor_adapter.py").is_file())


if __name__ == "__main__":
    unittest.main()
