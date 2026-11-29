"""Exercise the original Nitro clock math in a plain Java frame simulation."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STEP = ROOT / "devices/step-sequencer/step_sequencer.nitro"
PRISM = ROOT / "components/prism/prism_core.nitro"


def clock_fragment(source: str) -> str:
    state = source[source.index("   bool clock_running"):source.index("   i64 clock_tick = 0;") + len("   i64 clock_tick = 0;")]
    slot = source.index("   i32 phase_slot(")
    functions = source[source.index("   bool transport_tick("):source.index("\n   }", slot) + len("\n   }")]
    return state + "\n" + functions


JAVA = """
public class ClockProbe {
    enum I32 { VALUE }
    enum I64 { VALUE }
    enum F64 { VALUE }
    static final I32 i32 = I32.VALUE;
    static final I64 i64 = I64.VALUE;
    static final F64 f64 = F64.VALUE;
    static int cast(long value, I32 type) { return (int)value; }
    static long cast(double value, I64 type) { return (long)value; }
    static double cast(double value, F64 type) { return value; }
    static double fmax(double a, double b) { return Math.max(a, b); }
    static double fabs(double value) { return Math.abs(value); }
    static double floor(double value) { return Math.floor(value); }
    int note_length;
    float current_beats_per_frame;

    static void expect(boolean result, String message) {
        if (!result) throw new AssertionError(message);
    }

    static void stepHostPhase() {
        double increment = 134.0 / (60 * 44100);
        StepProbe stream = new StepProbe();
        int onsets = 0;
        for (int frame = 0; frame <= Math.ceil(2.0 / increment); ++frame) {
            if (stream.transport_tick(true, frame * increment, increment, 2, 0.25)) {
                expect(frame == (int)Math.ceil(onsets * 0.25 / increment), "wrong onset on the host stream");
                expect(stream.clock_tick == onsets, "wrong step on the host stream");
                onsets++;
            }
        }
        expect(onsets == 9, "missing onset on the host stream");
        for (int blockSize : new int[]{64, 256, 1024}) {
            StepProbe step = new StepProbe();
            double beforeBeat = 1.0 - increment;
            for (int frame = 0; frame < 3 * blockSize; ++frame) {
                expect(!step.transport_tick(true, beforeBeat, increment, 2, 0.25),
                       "held host phase triggered before the boundary");
            }
            expect(step.transport_tick(true, 1.0, increment, 2, 0.25) && step.clock_tick == 4,
                   "host boundary did not trigger");
            expect(!step.transport_tick(true, 1.0, increment, 2, 0.25), "duplicate at the boundary");
            expect(!step.transport_tick(true, 2.125, increment, 2, 0.25) && step.clock_reanchor,
                   "seek within a step must wait");
            expect(step.transport_tick(true, 1.25, increment, 2, 0.25) && step.clock_tick == 5,
                   "arrangement loop at a boundary");
            expect(!step.transport_tick(true, 1.25, increment, 3, 0.5), "off-grid rate change");
            expect(!step.transport_tick(false, 1.25, increment, 3, 0.5), "stop");
            expect(step.phase_slot(-1, 7) == 6 && step.phase_slot(37, 7) == 2, "short loop phase");
        }
    }

    void simulate(double origin, double firstIncrement, double secondIncrement, int tempoChange,
                  double stepLength, double swing, long firstTick, int... onsets) {
        int index = 0;
        for (int frame = 0; frame <= onsets[onsets.length - 1] + 1; ++frame) {
            double increment = frame < tempoChange ? firstIncrement : secondIncrement;
            double host = origin + Math.min(frame, tempoChange) * firstIncrement
                                 + Math.max(frame - tempoChange, 0) * secondIncrement;
            if (transport_tick(true, host, increment, 2, stepLength, swing)) {
                expect(index < onsets.length && onsets[index] == frame, "unexpected onset at " + frame);
                expect(clock_tick == firstTick + index, "wrong absolute step at " + frame);
                index++;
            }
        }
        expect(index == onsets.length, "missing onset");
    }

    public static void main(String[] args) {
        stepHostPhase();
        double normal = 2.0 / 48000;
        new ClockProbe().simulate(0, normal, normal, 0, 0.25, 0, 0, 0, 6000, 12000, 18000);
        new ClockProbe().simulate(9.125, normal, normal, 0, 0.25, 0, 37, 3000, 9000, 15000);
        new ClockProbe().simulate(1000000.25, normal, normal, 0, 0.25, 0, 4000001, 0, 6000, 12000);
        new ClockProbe().simulate(0, normal, normal, 0, 0.25, 0.25, 0, 0, 7500, 12000, 19500);
        new ClockProbe().simulate(0, normal, normal, 0, 1.0 / 6.0, 0, 0, 0, 4000, 8000, 12000);
        new ClockProbe().simulate(0, normal, normal, 0, 1.0 / 6.0, 0.25, 0, 0, 5000, 8000, 13000);
        new ClockProbe().simulate(0, normal, 2.5 / 48000, 7000, 0.25, 0, 0, 0, 6000, 11000, 15800);

        for (int blockSize : new int[]{64, 256, 1024}) {
            ClockProbe swing = new ClockProbe();
            double boundary = 0.3125;
            for (int frame = 0; frame < 3 * blockSize; ++frame) {
                expect(!swing.transport_tick(true, boundary - normal, normal, 2, 0.25, 0.25),
                       "held phase triggered before the swung boundary");
            }
            expect(swing.transport_tick(true, boundary, normal, 2, 0.25, 0.25) && swing.clock_tick == 1,
                   "host reached the swung boundary");
            expect(!swing.transport_tick(true, boundary, normal, 2, 0.25, 0.25), "duplicate swung onset");
        }

        ClockProbe seek = new ClockProbe();
        expect(seek.transport_tick(true, 0, normal, 2, 0.25, 0), "start at a boundary");
        expect(!seek.transport_tick(true, 3.125, normal, 2, 0.25, 0) && seek.clock_reanchor,
               "forward seek between boundaries");
        expect(seek.transport_tick(true, 1.25, normal, 2, 0.25, 0) && seek.clock_tick == 5,
               "arrangement loop at a boundary");
        expect(!seek.transport_tick(true, 1.25, normal, 3, 0.5, 0), "rate change inside a step");
        expect(!seek.transport_tick(false, 1.25, normal, 3, 0.5, 0), "stop");
        expect(seek.phase_slot(-1, 7) == 6 && seek.phase_slot(37, 7) == 2, "short loop phase");

        seek.note_length = 0;
        seek.current_beats_per_frame = (float)normal;
        expect(Math.abs(seek.length_samples() - 6000) < 0.001, "quarter-beat note at 120 BPM");
        seek.current_beats_per_frame = (float)(1.0 / 48000);
        expect(Math.abs(seek.length_samples() - 12000) < 0.001, "quarter-beat note at 60 BPM");
    }
"""


class NoteTransportTests(unittest.TestCase):
    def test_clock_alignment_and_prism_length_math(self):
        javac, java = shutil.which("javac"), shutil.which("java")
        if not javac or not java:
            self.skipTest("Java compiler and runtime are required for the clock simulation")
        prism = PRISM.read_text(encoding="utf-8")
        step = STEP.read_text(encoding="utf-8")
        length = prism[prism.index("   f64 length_beats()"):prism.index("   bool transport_tick(")]
        types = {"bool": "boolean", "i32": "int", "i64": "long", "f64": "double"}
        fragments = (clock_fragment(prism) + "\n" + length
                     + "\nstatic class StepProbe {\n" + clock_fragment(step) + "\n}\n")
        translated = re.sub(r"\b(bool|i32|i64|f64)(?=\s+\w)", lambda m: types[m[0]], fragments)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ClockProbe.java"
            path.write_text(JAVA + translated + "\n}\n", encoding="utf-8")
            subprocess.run([javac, "--release", "17", str(path)], check=True, timeout=30)
            subprocess.run([java, "-cp", temporary, "ClockProbe"], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
