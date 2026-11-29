"""Check Stutter's Dice pattern expressions in the exact-version panel evaluator."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from devices.stutter import build as builder
from scripts import compiler_profiles, document_lints


ROOT = Path(__file__).resolve().parents[1]
INPUTS = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"


class StutterDiceTests(unittest.TestCase):
    @unittest.skipUnless(INPUTS.is_file(), "Exact-version Bitwig compiler inputs are unavailable")
    def test_click_patterns_use_unique_grid_points_and_preserve_globals(self):
        inputs, _ = compiler_profiles.validate_inputs(INPUTS)
        with tempfile.TemporaryDirectory() as temporary:
            stage = Path(temporary)
            binary = stage / "stutter.ast"
            compiler_profiles.compile_source(builder.HERE / "stutter.nitro", binary, INPUTS)
            document = builder.build_document(binary.read_bytes(),
                                              (builder.HERE / "panel.sksl").read_text())
            objects = list(document_lints.owned_objects(document["body"]))
            dice, = (item for item in objects if item.get("class_id") == 3405
                     and document_lints._value(item, "#11122") ==
                     "Randomize slice count, positions and effects")
            seed, = (item for item in objects if document_lints._value(item, "#701") == "DICE_SEED")
            self.assertFalse(document_lints._value(seed, "#7489"))
            self.assertFalse(document_lints._value(seed, "#7490"))
            for item in objects:
                if item.get("class_id") == 1728:
                    self.assertNotIn("DICE_SEED", document_lints._value(item, "#6274", ""))

            # Each RHS reads the click's unchanged seed. Conditional position
            # writes preserve the old position when that slot is inactive.
            expressions = {}
            source = document_lints._value(dice, "#10185")
            for statement in source.split(";"):
                conditional = re.fullmatch(r"(.*?) \? (START_\d+)\.set_value\((.*)\) : 0", statement)
                if conditional:
                    condition, target, value = conditional.groups()
                    expression = f"({condition} ? {value} : {target}.value)"
                else:
                    target, expression = re.fullmatch(r"(\w+)\.set_value\((.*)\)", statement).groups()
                expressions[target] = expression.replace(".value", "")
            expected = {"DICE_SEED", "SELECTED_SLICE"}
            expected.update(f"{prefix}_{slot}" for prefix in ("MODE", "RATE", "LEVEL", "TONE")
                            for slot in builder.SLOTS)
            expected.update(f"START_{slot}" for slot in builder.SLOTS[1:])
            self.assertEqual(expected, set(expressions))

            cases, states = [], []
            seeds = (0, 1, 100, 2741, 65520, 1122, 19331, 32760, 41103, 52417, 61501)
            for length in range(4):
                for grid in range(3):
                    for initial_seed in seeds:
                        values = {"LENGTH": length, "GRID": grid, "DICE_SEED": initial_seed,
                                  **{f"START_{slot}": start for slot, start in
                                     zip(builder.SLOTS[1:], builder.STARTS[1:])}}
                        bindings = "\t".join(f"{key}={value}" for key, value in values.items())
                        cases.extend(bindings + "\t" + expression for expression in expressions.values())
                        states.append((length, grid, initial_seed))
            subprocess.run([inputs.get("javac", "javac"), "--release", "17", "-d", temporary,
                            str(ROOT / "tools/host_compiler/PanelExpressionProbe.java")],
                           check=True, capture_output=True, timeout=30)
            result = subprocess.run([inputs["java"], "-cp",
                                     os.pathsep.join((temporary, inputs["jar"], inputs["libs"])),
                                     "PanelExpressionProbe"], input="\n".join(cases),
                                    text=True, capture_output=True, check=True, timeout=90)
            current_profile = ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json"
            if current_profile.is_file():
                current, _ = compiler_profiles.validate_inputs(current_profile)
                result_617 = subprocess.run([
                    current["java"], "-Dnitro.frontend=windows-6.1.7", "-cp",
                    os.pathsep.join((temporary, current["jar"], current["libs"])), "PanelExpressionProbe",
                ], input="\n".join(cases), text=True, capture_output=True, check=True, timeout=90)
                self.assertEqual(result.stdout, result_617.stdout)

        output = result.stdout.splitlines()
        self.assertEqual(len(output), len(cases))
        for index, line in enumerate(output):
            self.assertFalse(line.startswith("ERROR:"), f"{list(expressions)[index % len(expressions)]}: {line}")
        lines = iter(output)
        patterns, counts = set(), set()
        for length, grid, initial_seed in states:
            with self.subTest(length=length, grid=grid, seed=initial_seed):
                values = {}
                for name in expressions:
                    line = next(lines)
                    self.assertFalse(line.startswith("ERROR:"), line)
                    values[name] = float(line)
                ticks, snap = 8 << length, 4 >> grid
                active = [slot for slot in builder.SLOTS if values[f"MODE_{slot}"] != 7]
                self.assertGreaterEqual(len(active), 2)
                self.assertLessEqual(len(active), min(8, ticks // snap))
                self.assertEqual(active, list(range(1, len(active) + 1)))
                positions = [0] + [values[f"START_{slot}"] for slot in active[1:]]
                self.assertEqual(positions, sorted(set(positions)))
                self.assertTrue(all(0 <= point < ticks and point % snap == 0 for point in positions))
                self.assertIn(values["MODE_1"], range(1, 6))
                for slot in active:
                    self.assertIn(values[f"MODE_{slot}"], range(7))
                    self.assertIn(values[f"RATE_{slot}"], range(len(builder.RATES)))
                    if slot <= 6:
                        self.assertTrue(0.75 <= values[f"LEVEL_{slot}"] <= 1)
                        self.assertTrue(-0.5 <= values[f"TONE_{slot}"] <= 0.5)
                    else:
                        self.assertIn(values[f"LEVEL_{slot}"], (1, 2))
                        self.assertIn(values[f"TONE_{slot}"], (0, 1, 2))
                self.assertEqual(values["SELECTED_SLICE"], 0)
                self.assertNotEqual(values["DICE_SEED"], initial_seed)
                self.assertTrue(0 <= values["DICE_SEED"] < builder.DICE_MODULUS)
                patterns.add(tuple(values[name] for name in expected if name != "DICE_SEED"))
                counts.add(len(active))
        self.assertEqual(counts, set(range(2, 9)))
        self.assertGreater(len(patterns), 100)
        self.assertIsNone(next(lines, None))
