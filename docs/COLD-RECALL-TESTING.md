# Reusable offline cold-recall tests

Status: Implemented for opt-in device, modulator and Grid module preflights.
Purpose: Catch state that works in a warm DSP instance but fails after its
instance memory has been discarded.

The shared scenarios live in
[`tests/cold_recall_support.py`](../tests/cold_recall_support.py). Gesture Loop's
[`test_gesture_loop_persistence.py`](../tests/test_gesture_loop_persistence.py)
is the exact-compiler reference adapter. Tests execute locally; they do not
start Bitwig or modify its installation, projects or presets.

## Declare the suite

New workspaces with persistent DSP state should declare a cold-recall suite.
Existing workspaces opt in when their persistence implementation is reviewed.
The same field works with hybrid device profiles and `source-document` for
devices, modulators and Grid modules:

```json
"preflight": {
  "profile": "source-document",
  "coldRecallTest": "test_my_device_recall.py"
}
```

Keep the workspace's existing profile. `coldRecallTest` names one `test_*.py`
file directly in `tests/`. It may equal `dspTest`; the source-document gate
then runs the complete file once through the stricter cold-recall runner.
Other DSP, document and ABI tests in that file run as well.

The gate emits `RECALL002` on a failed or unavailable declared check. It
requires passing exact-version LLVM verification and all three shared
scenarios from each participating test class. Skips, expected failures, an
empty suite or an unrelated passing suite cannot satisfy the contract.
The runner supplies `BITWIG_PREFLIGHT_COMPILER_INPUTS` and
`BITWIG_PREFLIGHT_LLVM_DIR`; it clears stale polyphonic IR paths and supplies
the current polyphonic output only when available.

LLVM execution is currently wired to the pinned Windows 6.1.3 and 6.1.7
frontends. A declared check blocks on unsupported targets instead of silently
passing. This includes the inherited check in a macOS manifest overlay until
an equivalent compiler/runtime route is implemented and verified on a Mac.

## Implement the adapter

Inherit `ColdRecallTestMixin` alongside `unittest.TestCase` and implement
`make_recall_adapter`. Compile the workspace's original source with the
selected exact-version profile, preferably reusing verified preflight LLVM
through `grid_dsp_support.grid_ir`. `cold_recall_support.jit_engine` verifies
and optimizes the IR and returns an engine that may be shared by fresh runtime
instances. Keep the engine alive while calling its compiled functions.

```python
import unittest

from cold_recall_support import ColdRecallTestMixin, jit_engine
from grid_dsp_support import grid_ir

class DeviceRecallTests(ColdRecallTestMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ir = grid_ir(SOURCE, sample_rate=44100, compiler_inputs=PROFILE)[0]
        cls.engine = jit_engine(ir)

    def make_recall_adapter(self):
        return DeviceRecallAdapter(self.engine)
```

`SOURCE`, `PROFILE` and `DeviceRecallAdapter` belong to the workspace's test.
The adapter implements these operations:

| Method | Contract |
| --- | --- |
| `create()` | Allocate fresh DSP instance state, ports and runtime storage. Shared executable code is allowed. |
| `prepare(instance)` | Record or set a deterministic non-default, nonzero state through the real DSP inputs. Reset playback to the same observation position used after restore. |
| `save(instance)` | Return immutable `bytes` containing only the state the host would retain, such as native array writebacks or persisted control values. |
| `restore(instance, payload, *, timestamp)` | Deliver decoded state through the real DSP input ABI using the supplied timestamp. A negative timestamp must remain a negative startup value. |
| `observe(instance)` | Return a deterministic, nonempty, finite numeric DSP output trace. It must distinguish the prepared state from defaults. A trace can contain interleaved channels or voices. |
| `close(instance)` | Release instance state without destroying shared executable code. |

Never use a raw Nitro instance-memory dump as the saved payload or carry a
source instance into the destination through adapter fields. Saving a raw
buffer would hide the missing host persistence path these tests must catch.
Choose a trace that changes over time when checking playback independence.
Set `recall_abs_tolerance` and `recall_rel_tolerance` on the test class only
when justified by the DSP; both default to `1e-6`.

## Shared scenarios

Each scenario first measures default output, prepares a non-default state,
serializes it, measures the expected output, closes the source and discards
its Python reference. Only immutable saved bytes and numeric expectations
cross the boundary.

1. **Initial values:** create a new instance, restore with timestamp
   `-2147483648`, and compare DSP output before changing any controls.
2. **Runtime values:** repeat with timestamp zero. Together these cases expose
   the event-only restore path that passed warm Gesture Loop tests.
3. **Independent instances:** restore the snapshot into two fresh runtimes,
   compare both to the source and compare their subsequent output independently.

Add workspace-specific tests for empty/legacy states, malformed data,
incomplete or reordered pages, mixed snapshot identifiers, writeback echoes,
clear during recall, full capacity and sample-rate changes as applicable.
Gesture Loop retains these tests beside the shared scenarios. Additional
document tests should roundtrip persisted payloads through the local document
codec when their storage format matters.

## Run and interpret

Run the normal exact-version preflight; its report includes
`Cold-recall regression tests`. For Gesture Loop:

```powershell
./.venv/Scripts/python.exe scripts/offline-device-matrix.py --only gesture-loop --compiler-inputs local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json
```

A passing result proves the adapter's state transfer into a fresh compiled
DSP. The adapter is part of the test's trust boundary: it must model the actual
state holder and port delivery. It does not prove that Bitwig wrote or read a
real `.bwpreset` or `.bwproject`, scheduled the graph, or selected the intended
registered build. Full project and preset restart tests remain mandatory under
[`BITWIG-TESTING.md`](BITWIG-TESTING.md).
