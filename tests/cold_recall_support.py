"""Reusable offline cold-recall scenarios; workspace adapters own the DSP ABI.

Only immutable serialized host state crosses the source/destination boundary.
These checks model delivery to a fresh DSP, not Bitwig project/preset writing.
"""

from __future__ import annotations

from dataclasses import dataclass
import gc
import math
from typing import Any, Protocol, Sequence


COLD_START_TIMESTAMP = -(2**31)


class ColdRecallAdapter(Protocol):
    """Connect the shared scenarios to a device, modulator or Grid DSP.

    create must allocate fresh instance state. prepare must establish a
    non-default, nonzero saved state. save exports host-owned state as bytes,
    never a raw Nitro instance-memory dump. restore delivers those bytes using
    the supplied timestamp. observe returns a deterministic output trace,
    aligned to the same starting position after prepare and restore. close
    releases instance state, without destroying a shared compiled engine.
    """

    def create(self) -> Any: ...
    def prepare(self, instance: Any) -> None: ...
    def save(self, instance: Any) -> bytes: ...
    def restore(self, instance: Any, payload: bytes, *, timestamp: int) -> None: ...
    def observe(self, instance: Any) -> Sequence[float]: ...
    def close(self, instance: Any) -> None: ...


@dataclass(frozen=True)
class SavedRecall:
    payload: bytes
    expected: tuple[float, ...]


class ColdRecallTestMixin:
    """Inherit alongside unittest.TestCase and implement make_recall_adapter.

    Reuse the workspace's exact-compiler engine; allocate new runtime state
    inside the adapter. Add workspace-specific partial delivery, clear,
    malformed state and sample-rate tests beside these common scenarios.
    """

    recall_abs_tolerance = 1e-6
    recall_rel_tolerance = 1e-6
    required_cold_recall_tests = frozenset({
        "test_cold_recall_initial_values",
        "test_cold_recall_runtime_values",
        "test_cold_recall_independent_instances",
    })

    def make_recall_adapter(self) -> ColdRecallAdapter:
        raise NotImplementedError("Provide the workspace's DSP/state adapter")

    def _recall_trace(self, adapter, instance):
        trace = tuple(float(value) for value in adapter.observe(instance))
        self.assertTrue(trace, "Recall must measure a nonempty DSP output trace")
        self.assertTrue(all(math.isfinite(value) for value in trace),
                        "Recall output contains non-finite values")
        return trace

    def _recall_close(self, first, second):
        return len(first) == len(second) and all(
            math.isclose(a, b, abs_tol=self.recall_abs_tolerance,
                         rel_tol=self.recall_rel_tolerance) for a, b in zip(first, second))

    def _recall_snapshot(self, adapter):
        source = adapter.create()
        try:
            default = self._recall_trace(adapter, source)
            adapter.prepare(source)
            payload = adapter.save(source)
            self.assertIsInstance(payload, bytes,
                                  "Export serialized host state as immutable bytes")
            self.assertTrue(payload, "Saved state must not be empty")
            expected = self._recall_trace(adapter, source)
            self.assertTrue(any(abs(value) > self.recall_abs_tolerance for value in expected),
                            "A zero output cannot prove nonzero recall")
            self.assertFalse(self._recall_close(default, expected),
                             "The recorded fixture must differ from default output")
            snapshot = SavedRecall(payload, expected)
        finally:
            adapter.close(source)
        del source
        gc.collect()
        return snapshot

    def _assert_recalled_trace(self, expected, actual):
        self.assertEqual(len(expected), len(actual), "Recall trace length changed")
        for index, (before, after) in enumerate(zip(expected, actual)):
            self.assertTrue(math.isclose(before, after, abs_tol=self.recall_abs_tolerance,
                                         rel_tol=self.recall_rel_tolerance),
                            f"Recall output differs at sample {index}: {before} != {after}")

    def _exercise_recall(self, timestamp):
        adapter = self.make_recall_adapter()
        saved = self._recall_snapshot(adapter)
        destination = adapter.create()
        try:
            adapter.restore(destination, saved.payload, timestamp=timestamp)
            self._assert_recalled_trace(saved.expected, self._recall_trace(adapter, destination))
        finally:
            adapter.close(destination)

    def test_cold_recall_initial_values(self):
        self._exercise_recall(COLD_START_TIMESTAMP)

    def test_cold_recall_runtime_values(self):
        self._exercise_recall(0)

    def test_cold_recall_independent_instances(self):
        adapter = self.make_recall_adapter()
        saved = self._recall_snapshot(adapter)
        first = adapter.create()
        try:
            second = adapter.create()
            try:
                self.assertIsNot(first, second, "create must allocate separate runtime objects")
                for instance in (first, second):
                    adapter.restore(instance, saved.payload, timestamp=COLD_START_TIMESTAMP)
                    self._assert_recalled_trace(saved.expected, self._recall_trace(adapter, instance))
                self._assert_recalled_trace(self._recall_trace(adapter, first),
                                            self._recall_trace(adapter, second))
            finally:
                adapter.close(second)
        finally:
            adapter.close(first)


def jit_engine(ir: str):
    """Verify and execute exact-compiler IR while keeping engines reusable."""
    from llvmlite import binding as llvm

    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    module = llvm.parse_assembly(ir)
    module.verify()
    machine = llvm.Target.from_default_triple().create_target_machine()
    with llvm.create_pipeline_tuning_options(speed_level=2) as options:
        with llvm.create_pass_builder(machine, options) as builder:
            with builder.getModulePassManager() as passes:
                passes.run(module, builder)
    engine = llvm.create_mcjit_compiler(module, machine)
    engine.finalize_object()
    return engine
