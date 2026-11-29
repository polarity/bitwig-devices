"""Exercise saved Gesture Loop curves through the exact compiler's DSP ABI."""

from __future__ import annotations

import ctypes as c
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from grid_dsp_support import InputEventPort, ROOT, aligned, grid_ir
from cold_recall_support import ColdRecallTestMixin, COLD_START_TIMESTAMP, jit_engine


WORKSPACE = ROOT / "modulators/gesture-loop"
PROFILE = Path(os.environ.get("BITWIG_PREFLIGHT_COMPILER_INPUTS",
                             ROOT / "local/host-tools/windows-x86_64-bitwig-6.1.3/compiler-inputs.json"))
STATE_SIZE = 15003
PAGE_SIZE = 256
PAGE_POINTS = 250
PAGE_COUNT = 60


class StateEvent(c.Structure):
    _fields_ = [("timestamp", c.c_int32), ("values", c.c_float * PAGE_SIZE)]


class Runtime:
    def __init__(self, engine):
        pointer = c.c_void_p

        def entry(suffix, result, *args):
            address = engine.get_function_address(f"__NCgesture_loop_{suffix}")
            if not address:
                raise ValueError(f"Missing compiled entry point {suffix}")
            return c.CFUNCTYPE(result, *args)(address)

        self.state = aligned(c.c_uint8 * entry("sizeof", c.c_uint64)())
        entry("ctor", None, pointer, pointer, pointer)(self.state, None, None)
        self.process = entry("process", c.c_int32, pointer, pointer, c.c_uint64,
                             pointer, pointer, pointer, pointer)
        self.control = aligned(c.c_float)
        self.level = aligned(c.c_float)
        self.recording = aligned(c.c_float)
        self.inputs = aligned(pointer * 1)
        self.outputs = aligned(pointer * 2)
        self.inputs[0] = c.addressof(self.control)
        self.outputs[:] = (c.addressof(self.level), c.addressof(self.recording))
        self.flags = aligned(c.c_uint64)
        self.commands = [c.c_int32(0), c.c_int32(0)]
        self.restored = [StateEvent(0) for _ in range(PAGE_COUNT)]
        self.input_ports = aligned(InputEventPort * (2 + PAGE_COUNT))
        for port, event in zip(self.input_ports, [*self.commands, *self.restored], strict=True):
            port.data = c.addressof(event)
            port.stride = c.sizeof(event)
        self.saved_events = [(StateEvent * 2)() for _ in range(PAGE_COUNT)]
        self.output_ports = aligned(InputEventPort * PAGE_COUNT)
        for port, events in zip(self.output_ports, self.saved_events, strict=True):
            port.data = c.addressof(events)
            port.stride = c.sizeof(StateEvent)
            port.unused_capacity = len(events)
        self.latest_saved = None

    def step(self, value=0.0, *, record=False, clear=False, restore=None, pages=None, startup=False):
        self.control.value = value
        self.input_ports[0].count = int(record)
        self.input_ports[1].count = int(clear)
        if restore is not None:
            pages = {page: restore[page * PAGE_POINTS:(page + 1) * PAGE_POINTS]
                     + restore[15000:] + [1.0, 0.0, 0.0] for page in range(PAGE_COUNT)}
        for page, event in enumerate(self.restored):
            event.timestamp = -2147483648 if startup else 0
            self.input_ports[2 + page].count = int(pages is not None and page in pages)
            if self.input_ports[2 + page].count:
                event.values[:] = pages[page]
        for port in self.output_ports:
            port.count = 0
        self.process(self.state, self.inputs, 1, self.outputs, c.byref(self.flags),
                     self.input_ports, self.output_ports)
        if self.output_ports[0].count:
            self.latest_saved = [value for page, port in zip(self.saved_events, self.output_ports, strict=True)
                                 for value in page[port.count - 1].values[:PAGE_POINTS]]
            self.latest_saved += list(self.saved_events[0][0].values[250:253])
        return self.level.value


class GestureLoopRecallAdapter:
    """Serialize native saved pages; never transfer the Nitro instance buffer."""

    def __init__(self, engine):
        self.engine = engine

    def create(self):
        return Runtime(self.engine)

    def prepare(self, runtime):
        runtime.step(0.1, record=True)
        for frame in range(11025):
            runtime.step(0.1 + 0.8 * (frame + 1) / 11025)
        runtime.step(0.9, record=True)

    def save(self, runtime):
        # The native host receives each page with its version/count/duration/serial.
        return b"".join(struct.pack(f"<{PAGE_SIZE}f", *events[port.count - 1].values)
                        for events, port in zip(runtime.saved_events, runtime.output_ports, strict=True))

    def restore(self, runtime, payload, *, timestamp):
        if len(payload) != PAGE_COUNT * PAGE_SIZE * 4:
            raise ValueError("Invalid saved page payload size")
        pages = {page: struct.unpack_from(f"<{PAGE_SIZE}f", payload, page * PAGE_SIZE * 4)
                 for page in range(PAGE_COUNT)}
        if timestamp not in (COLD_START_TIMESTAMP, 0):
            raise ValueError("Unsupported initialization timestamp")
        runtime.step(pages=pages, startup=timestamp == COLD_START_TIMESTAMP)

    def observe(self, runtime):
        return [runtime.level.value] + [runtime.step() for _ in range(31)]

    def close(self, runtime):
        runtime.state = None


@unittest.skipUnless(sys.platform == "win32" and PROFILE.is_file(), "needs a pinned Windows Nitro compiler")
class CompiledPersistenceTests(ColdRecallTestMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engines = {}
        for sample_rate in (44100, 48000):
            ir = grid_ir(WORKSPACE / "gesture_loop.nitro", sample_rate=sample_rate,
                         compiler_inputs=PROFILE)[0]
            cls.engines[sample_rate] = jit_engine(ir)

    def make_recall_adapter(self):
        return GestureLoopRecallAdapter(self.engines[44100])

    def record_curve(self, sample_rate=44100, frames=11025):
        runtime = Runtime(self.engines[sample_rate])
        runtime.step(0.1, record=True)
        for frame in range(frames):
            runtime.step(0.1 + 0.8 * (frame + 1) / frames)
        runtime.step(0.9, record=True)
        return runtime

    def test_completed_curve_restarts_in_fresh_instance_and_ignores_writeback(self):
        recorded = self.record_curve()
        payload = recorded.latest_saved
        self.assertEqual(payload[15000], 1.0)
        self.assertGreater(payload[15001], 60)
        self.assertAlmostEqual(payload[15002], 11024 / 44100, places=7)
        first = Runtime(self.engines[44100])
        second = Runtime(self.engines[44100])
        self.assertAlmostEqual(first.step(restore=payload), 0.1, places=6)
        second.step(restore=payload)
        self.assertIsNone(first.latest_saved, "recall must not write startup defaults")
        for _ in range(1000):
            self.assertEqual(first.step(), second.step())
        # The native state holder may report the packet it just received.
        self.assertEqual(first.step(restore=payload), second.step())
        self.assertEqual(first.recording.value, 0.0)

    def test_cold_start_values_restore_without_a_runtime_event(self):
        payload = [0.25, 0.75] + [0.0] * 14998 + [1.0, 2.0, 0.5]
        runtime = Runtime(self.engines[44100])
        self.assertAlmostEqual(runtime.step(0.6, restore=payload, startup=True), 0.25, places=6)
        self.assertIsNone(runtime.latest_saved, "startup must preserve the saved host array")
        self.assertGreater(runtime.step(), 0.25)

    def test_split_cold_start_pages_are_retained_until_the_set_is_complete(self):
        pages = {page: [0.25] * PAGE_POINTS + [1.0, 15000.0, 60.0, 14.0, 0.0, 0.0]
                 for page in range(PAGE_COUNT)}
        runtime = Runtime(self.engines[44100])
        first = {page: pages[page] for page in range(30)}
        second = {page: pages[page] for page in range(30, 60)}
        self.assertAlmostEqual(runtime.step(0.6, pages=first, startup=True), 0.6, places=6)
        self.assertEqual(runtime.step(0.6, pages=second, startup=True), 0.25)
        runtime.step(clear=True)
        self.assertEqual(runtime.saved_events[0][0].values[253], 15.0)

    def test_duration_survives_a_samplerate_change(self):
        payload = self.record_curve().latest_saved
        runtime = Runtime(self.engines[48000])
        first = runtime.step(restore=payload)
        frames = round(payload[15002] * 48000)
        for _ in range(frames - 1):
            runtime.step()
        self.assertAlmostEqual(runtime.step(), first, places=6)

    def test_clear_and_armed_capture_save_an_empty_state(self):
        runtime = self.record_curve()
        for command in ({"clear": True}, {"record": True}):
            runtime.step(0.3, **command)
            self.assertEqual(runtime.latest_saved[15001:], [0.0, 0.0])
            self.assertEqual(runtime.latest_saved[:15000], [0.0] * 15000)
            restored = Runtime(self.engines[44100])
            self.assertAlmostEqual(restored.step(0.7, restore=runtime.latest_saved), 0.7, places=6)

    def test_recording_publishes_a_playable_partial_curve(self):
        runtime = Runtime(self.engines[44100])
        runtime.step(0.1, record=True)
        for frame in range(22050):
            runtime.step(0.1 + frame / 44100)
        self.assertEqual(runtime.recording.value, 1.0)
        payload = runtime.latest_saved
        self.assertGreater(payload[15001], 2)
        self.assertGreater(payload[15002], 0.24)
        restored = Runtime(self.engines[44100])
        restored.step(restore=payload)
        self.assertEqual(restored.recording.value, 0.0)
        self.assertGreater(restored.step(), 0.09)

    def test_legacy_empty_and_invalid_states_fall_back_to_manual_control(self):
        payload = self.record_curve().latest_saved
        mutations = ((15000, 2), (15001, 15001), (15001, -1), (15001, 1.5),
                     (15001, float("nan")), (15002, float("inf")),
                     (15002, -1), (15002, 61), (15002, 0), (0, float("nan")))
        for index, value in mutations:
            with self.subTest(index=index, value=value):
                bad = payload.copy()
                bad[index] = value
                runtime = Runtime(self.engines[44100])
                self.assertAlmostEqual(runtime.step(0.7, restore=bad), 0.7, places=6)
        runtime = Runtime(self.engines[44100])
        self.assertAlmostEqual(runtime.step(0.7, restore=[0.0] * STATE_SIZE), 0.7, places=6)

    def test_full_capacity_curve_can_be_recalled_and_replaced(self):
        payload = [float(index % 101) / 100 for index in range(15000)] + [1.0, 15000.0, 60.0]
        runtime = Runtime(self.engines[44100])
        self.assertEqual(runtime.step(restore=payload), 0.0)
        self.assertGreater(runtime.step(), 0.0)
        replacement = payload.copy()
        replacement[0] = 0.75
        self.assertEqual(runtime.step(restore=replacement), 0.75)
        runtime.step(0.4, record=True)
        self.assertEqual(runtime.latest_saved[15001], 0.0)

    def test_partial_and_out_of_order_pages_wait_for_a_complete_snapshot(self):
        payload = [0.2, 0.8] + [0.0] * 14998 + [1.0, 2.0, 0.5]
        pages = {page: payload[page * PAGE_POINTS:(page + 1) * PAGE_POINTS]
                 + payload[15000:] + [7.0, 0.0, 0.0] for page in range(PAGE_COUNT)}
        runtime = Runtime(self.engines[44100])
        for page in reversed(range(1, PAGE_COUNT)):
            self.assertAlmostEqual(runtime.step(0.6, pages={page: pages[page]}), 0.6, places=6)
        self.assertAlmostEqual(runtime.step(pages={0: pages[0]}), 0.2, places=6)

    def test_pages_from_different_snapshots_are_not_combined(self):
        def pages(serial):
            return {page: [serial / 10] * PAGE_POINTS + [1.0, 15000.0, 60.0, serial, 0.0, 0.0]
                    for page in range(PAGE_COUNT)}

        first, second = pages(1), pages(2)
        runtime = Runtime(self.engines[44100])
        runtime.step(0.6, pages={page: first[page] for page in range(30)})
        self.assertAlmostEqual(runtime.step(0.6, pages={page: second[page] for page in range(30, 60)}), 0.6, places=6)
        self.assertAlmostEqual(runtime.step(pages={page: second[page] for page in range(30)}), 0.2, places=6)

    def test_clear_in_the_recall_block_takes_effect(self):
        payload = [0.2, 0.8] + [0.0] * 14998 + [1.0, 2.0, 0.5]
        runtime = Runtime(self.engines[44100])
        self.assertAlmostEqual(runtime.step(0.6, restore=payload, clear=True), 0.6, places=6)
        self.assertEqual(runtime.latest_saved[15001:], [0.0, 0.0])


class StateDocumentTests(unittest.TestCase):
    def test_native_array_owns_the_bidirectional_saved_payload(self):
        spec = importlib.util.spec_from_file_location("gesture_state_build", WORKSPACE / "build.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        spec = importlib.util.spec_from_file_location("gesture_state_shell", WORKSPACE / "current_format.py")
        shell = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(shell)
        ast, panel_ast = builder.load_asts()
        panel, graph, size = builder.editor_contracts()
        document = builder.build_document(shell.modulator_shell(), shell.component_templates(),
                                          ast, panel_ast, panel, graph, size)
        objects = list(builder.iter_objects(document["body"]))
        states = [item for item in objects if item["class_id"] == 1870]
        self.assertEqual(len(states), PAGE_COUNT)
        state = states[0]
        self.assertEqual(state["fields"]["preset_identifier#6614"]["value"], "GESTURE_LOOP_RECORDING_V1_00")
        self.assertEqual(len(state["fields"]["data#6609"]["value"]), PAGE_SIZE)
        self.assertEqual(state["fields"]["data_size#6613"]["value"], PAGE_SIZE)
        core = next(item for item in objects if item.get("class_name") == "nitro_atom"
                    and len(item["fields"]["nitro_inputs#15756"]["value"]) == 3 + PAGE_COUNT)
        for key, index in (("nitro_inputs#15756", 3), ("nitro_outputs#15757", 2)):
            port = core["fields"][key]["value"][index]["Object"]["fields"]
            if index == 3:
                self.assertEqual(port["kind#8561"]["value"], 3)
                self.assertEqual(port["channel_count#8559"]["value"], 1)
                self.assertEqual(port["event_size#8565"]["value"], 0)
                self.assertEqual(port["event_type#8566"]["value"], "")
            else:
                self.assertEqual(port["kind#8561"]["value"], 2)
                self.assertEqual(port["event_size#8565"]["value"], PAGE_SIZE * 4)
                self.assertEqual(port["event_size#8565"]["type"], "Int32")
                self.assertEqual(port["event_type#8566"]["value"], f"[ {PAGE_SIZE} x float ]")
            self.assertEqual(port["name#8557"]["value"], "restore[0]" if index == 3 else "saved[0]")
        core_id, state_id = objects.index(core) + 1, objects.index(state) + 1
        readback = core["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][3]["Object"]["fields"]
        writeback = state["fields"]["settings#6194"]["value"]["fields"]["inport_connections#614"]["value"][0]["Object"]["fields"]
        self.assertEqual(readback["source_component#248"]["type"], "Object")
        self.assertIs(readback["source_component#248"]["value"], state)
        self.assertEqual(writeback["source_component#248"]["value"], core_id)
        children = document["body"]["fields"]["child_components#173"]["value"]
        self.assertIn({"ObjectRef": state_id}, children)

        # A saved recording must survive document serialization with nonzero values.
        state["fields"]["data#6609"]["value"] = [0.25, 0.75] + [0.0] * 248 + [1.0, 2.0, 0.1, 1.0, 0.0, 0.0]
        codec = ROOT / "tools/document_codec/target/release/bwmodule-parser.exe"
        if not codec.is_file():
            self.skipTest("repository document codec has not been built")
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temporary:
            source = Path(temporary) / "recorded.json"
            binary = Path(temporary) / "recorded.bwmodulator"
            source.write_text(json.dumps(document), encoding="utf-8")
            subprocess.run([str(codec), "from-json", str(source), str(binary)], check=True)
            result = subprocess.run([str(codec), "to-json", str(binary)], check=True, capture_output=True, text=True)
            restored = next(item for item in builder.iter_objects(json.loads(result.stdout)["body"])
                            if item["class_id"] == 1870)
            self.assertEqual(restored["fields"]["data#6609"]["value"], state["fields"]["data#6609"]["value"])


if __name__ == "__main__":
    unittest.main()
