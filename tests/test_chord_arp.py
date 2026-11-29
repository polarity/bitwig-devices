"""Run Chord Arp's original Nitro state machine with synthetic transport and events."""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1] / "devices" / "chord-arp"
TYPES = {"bool": "boolean", "i32": "int", "i64": "long", "f32": "float", "f64": "double"}


def component_body(file: str) -> str:
    source = (WORKSPACE / file).read_text(encoding="utf-8")
    return source[source.index("{") + 1:source.rindex("}")]


def java_types(source: str) -> str:
    return re.sub(r"\b(bool|i32|i64|f32|f64)(?=\s+\w)", lambda match: TYPES[match[0]], source)


def playback_body() -> str:
    source = component_body("chord_arp.nitro")
    source = re.sub(r"audio_inport f32 (\w+) = ([\d.]+);", r"float \1 = \2f;", source)
    source = re.sub(r"(?:audio|value)_inport ", "", source)
    source = re.sub(r"(?:audio_outport )?f32<4> (\w+);", r"float[] \1 = new float[4];", source)
    source = re.sub(r"(i32|f32)\[(\d+)\] (\w+);",
                    lambda m: f"{TYPES[m[1]]}[] {m[3]} = new {TYPES[m[1]]}[{m[2]}];", source)
    source = source.replace("event_outport NoteEvent note_out;", "")
    source = source.replace("event_inport NoteEvent note_thru", "void input(NoteEvent note_thru)")
    source = re.sub(r"(?m)^   process$", "   void frame()", source)
    source = re.sub(
        r"send_emplace note_out (\w+)\s*\{\s*\1.type = \1.(\w+);\s*\1.channel = 0;"
        r"\s*\1.key = (.*?);\s*\1.v = (.*?);\s*\}",
        r"events.add(new NoteEvent(NoteEvent.\2, \3, (float)(\4)));", source,
    )
    return java_types(source)


def randomizer_body() -> str:
    source = component_body("randomizer.nitro")
    source = re.sub(r"event_outport f32 \w+;", "", source)
    source = re.sub(r"(?:audio|value)_inport ", "", source)
    source = source.replace("event_inport void randomize", "void randomize()")
    source = re.sub(r"\bsend (\w+) (.*?);", r'writes.put("\1", \2);', source)
    source = re.sub(r"\b(\d+\.\d+)\b", r"\1f", source)
    return java_types(source)


JAVA = """
import java.util.*;

public class ChordArpProbe {
    enum Type { INT, LONG, FLOAT, DOUBLE }
    static final Type i32 = Type.INT, i64 = Type.LONG, f32 = Type.FLOAT, f64 = Type.DOUBLE;
    static int cast(double value, Type type) { return (int)value; }
    static long cast(long value, Type type) { return value; }
    static double floor(double value) { return Math.floor(value); }
    static double fmin(double a, double b) { return Math.min(a, b); }
    static double fmax(double a, double b) { return Math.max(a, b); }
    static double fabs(double value) { return Math.abs(value); }
    static class EC { static final int samplerate = 48000; }
    record NoteEvent(int type, int key, float v) {
        static final int NOTE_ON = 1, NOTE_OFF = 0;
    }
    static void expect(boolean result, String message) {
        if (!result) throw new AssertionError(message);
    }

    static class Playback {
        List<NoteEvent> events = new ArrayList<>();
        void on(int key, float v) { input(new NoteEvent(NoteEvent.NOTE_ON, key, v)); }
        void off(int key) { input(new NoteEvent(NoteEvent.NOTE_OFF, key, 0)); }
        void advance(double beat, boolean playing, float increment) {
            beat_time = beat;
            transport_playing = playing;
            beats_per_frame = increment;
            frame();
        }
        void advance(double beat) { advance(beat, true, 1.0f / 4096); }
        NoteEvent last() { return events.get(events.size() - 1); }
        PLAYBACK_SOURCE
    }

    static class Randomizer {
        Map<String, Float> writes = new LinkedHashMap<>();
        RANDOMIZER_SOURCE
    }

    static void verifyRandomize() {
        Randomizer loader = new Randomizer();
        loader.loop_start = 4;
        loader.loop_end = 9;
        loader.rank_min = 1;
        loader.rank_max = 4;
        var seen = new HashSet<Float>();
        for (int roll = 0; roll < 20; ++roll) {
            loader.writes.clear();
            loader.randomize();
            expect(loader.writes.size() == 6, "roll must stay within the six-step loop");
            var firstPass = new HashSet<Float>();
            float previous = -1;
            for (int i = 4; i <= 9; ++i) {
                float rank = loader.writes.get(String.format(Locale.ROOT, "rank_%02d", i));
                expect(rank >= 1 && rank <= 4 && rank == Math.floor(rank), "rank must stay within 1–4");
                expect(rank != previous, "rank may not repeat at the refill boundary");
                if (i <= 7) firstPass.add(rank);
                seen.add(rank);
                previous = rank;
            }
            expect(firstPass.equals(Set.of(1f, 2f, 3f, 4f)), "each allowed rank appears before a repeat");
        }
        expect(seen.equals(Set.of(1f, 2f, 3f, 4f)), "roll reaches both rank limits");
        loader.writes.clear();

        for (int maximum : new int[]{3, 8}) {
            loader.rank_min = 0;
            loader.rank_max = maximum;
            seen.clear();
            for (int roll = 0; roll < 20; ++roll) {
                loader.writes.clear();
                loader.randomize();
                seen.addAll(loader.writes.values());
            }
            expect(Collections.min(seen) == 0 && Collections.max(seen) == maximum,
                   "Rest and the upper limit must both be available");
        }
        loader.writes.clear();

        loader.loop_start = 12;
        loader.loop_end = 6;
        loader.rank_min = 0;
        loader.rank_max = 0;
        loader.randomize();
        expect(loader.writes.equals(Map.of("rank_06", 0f)), "crossed loop selects End, and Rest is a valid rank");
        loader.writes.clear();
        loader.loop_start = 1;
        loader.loop_end = 16;
        loader.rank_min = 8;
        loader.rank_max = 3;
        loader.randomize();
        expect(loader.writes.size() == 16 && Set.copyOf(loader.writes.values()).equals(Set.of(3f, 4f, 5f, 6f, 7f, 8f)),
               "crossed rank bounds preserve the inclusive interval");
        Playback arp = new Playback();
        arp.rank_min = 8;
        arp.rank_max = 3;
        arp.advance(0, false, 1.0f / 4096);
        expect((int)arp.ui_playback[3] == 1 + 32 * 8 + 512 * 3, "both handles retain their own positions");
    }

    static void verifyNotes() {
        Playback arp = new Playback();
        arp.rank_01 = 5;
        arp.rank_02 = 6;
        arp.rank_03 = 8;
        arp.rank_04 = 0;
        arp.loop_end = 4;
        arp.gate = 1.0f;
        arp.on(71, .61f);
        arp.on(64, .62f);
        arp.on(60, .63f);
        arp.on(67, .64f);
        arp.on(60, .91f);
        arp.off(60);
        arp.advance(0);
        expect(arp.last().equals(new NoteEvent(NoteEvent.NOTE_ON, 60, .91f)), "rank 5 or duplicate velocity");
        arp.advance(.25);
        expect(arp.last().key == 64, "rank 6");
        arp.advance(.50);
        expect(arp.last().key == 71, "rank 8");
        arp.advance(.75);
        expect(arp.step == 3 && arp.last().type == NoteEvent.NOTE_OFF, "rest still occupies a step");
        arp.off(71);
        arp.off(64);
        arp.off(67);
        arp.advance(1.0);
        arp.advance(1.25);
        expect(arp.events.get(arp.events.size() - 2).type == NoteEvent.NOTE_OFF && arp.last().key == 60,
               "same-pitch retrigger pairs off before on");
        arp.off(60);
        arp.advance(1.25 + 1.0 / 4096);
        expect(arp.last().type == NoteEvent.NOTE_OFF && arp.active_key == -1, "final release ends gate");
        int count = arp.events.size();
        arp.advance(1.50);
        expect(arp.events.size() == count && arp.step == 2, "empty chord advances silently");
        arp.on(65, .88f);
        arp.advance(2.0);
        arp.off(65);
        arp.on(61, .77f);
        arp.advance(2.25);
        expect(arp.step == 1 && arp.last().key == 61, "chord change preserves phase");
        arp.advance(3.125);
        expect(arp.last().type == NoteEvent.NOTE_OFF, "off-grid seek releases without onset");
        arp.advance(3.5);
        arp.advance(3.5, false, 1.0f / 4096);
        expect(arp.active_key == -1 && arp.last().type == NoteEvent.NOTE_OFF, "stop releases note");
    }

    static void verifyClock() {
        for (int length : new int[]{1, 3, 6, 16}) {
            Playback arp = new Playback();
            arp.loop_start = length <= 6 ? 4 : 1;
            arp.loop_end = arp.loop_start + length - 1;
            for (int tick = 0; tick < 33; ++tick) {
                arp.advance(tick * .25);
                expect(arp.step == (int)arp.loop_start - 1 + tick % length, "wrong loop phase");
            }
        }
        Playback arp = new Playback();
        arp.on(60, .7f);
        arp.advance(.125);
        expect(arp.events.isEmpty(), "off-grid transport start must wait");
        for (int i = 513; i <= 1024; ++i) arp.advance(i / 4096.0);
        expect(arp.events.size() == 1 && arp.step == 1, "first grid-aligned onset");
        for (int i = 1; i <= 500; ++i) arp.advance(.25 + i / 8192.0, true, 1.0f / 8192);
        expect(arp.events.size() == 1, "tempo change must not retrigger or end early");
        for (int i = 501; i <= 1434; ++i) arp.advance(.25 + i / 8192.0, true, 1.0f / 8192);
        expect(arp.events.size() == 2 && arp.last().type == NoteEvent.NOTE_OFF, "gate stays at 70% in beats");
    }

    static void verifyVelocity() {
        Playback arp = new Playback();
        arp.gate = 1.0f;
        arp.on(60, .8f);
        arp.advance(0);
        expect(arp.last().equals(new NoteEvent(NoteEvent.NOTE_ON, 60, .8f)), "100% preserves note velocity");
        arp.velocity_scale = 50;
        arp.advance(1.0 / 4096);
        expect(arp.events.size() == 1, "velocity changes apply at the next onset");
        arp.advance(.25);
        expect(arp.last().equals(new NoteEvent(NoteEvent.NOTE_ON, 60, .4f)), "50% scales note velocity");
        arp.velocity_scale = 0;
        arp.advance(.5);
        expect(arp.events.size() == 4 && arp.last().type == NoteEvent.NOTE_OFF, "0% produces no new note-on");
        arp.advance(.75);
        expect(arp.events.size() == 4 && arp.step == 3, "0% leaves the playhead advancing");
        arp.velocity_scale = 25;
        arp.advance(1.0);
        expect(arp.last().equals(new NoteEvent(NoteEvent.NOTE_ON, 60, .2f)), "velocity resumes at the next step");
    }

    public static void main(String[] args) {
        verifyRandomize();
        verifyNotes();
        verifyClock();
        verifyVelocity();
    }
}
"""


class ChordArpTests(unittest.TestCase):
    def test_rank_patterns_and_transport_events(self):
        javac, java = shutil.which("javac"), shutil.which("java")
        if not javac or not java:
            self.skipTest("Java compiler and runtime are required for the frame simulation")
        with tempfile.TemporaryDirectory() as temporary:
            source = (JAVA.replace("PLAYBACK_SOURCE", playback_body())
                      .replace("RANDOMIZER_SOURCE", randomizer_body()))
            # Java needs real casts to preserve the floating-point gate and velocity values.
            source = re.sub(r"cast\(([^(),]+), f(32|64)\)",
                            lambda m: f"({'float' if m[2] == '32' else 'double'})({m[1]})", source)
            source = source.replace("cast(fmin(fmax(gate, 0.05), 1.0), f64)", "fmin(fmax(gate, 0.05), 1.0)")
            source = source.replace("cast(floor((host_beat + rounding) * 4.0), i64)", "(long)floor((host_beat + rounding) * 4.0)")
            source = source.replace("cast(tick % cast(length, i64), i32)", "(int)(tick % (long)length)")
            source = source.replace("cast((cast(random_seed, i64) * 48271) % 2147483647, i32)",
                                    "(int)(((long)random_seed * 48271) % 2147483647)")
            path = Path(temporary) / "ChordArpProbe.java"
            path.write_text(source, encoding="utf-8")
            subprocess.run([javac, "--release", "17", str(path)], check=True, timeout=30)
            subprocess.run([java, "-cp", temporary, "ChordArpProbe"], check=True, timeout=30)
