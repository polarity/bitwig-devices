# Audio Buffer

Audio Buffer is an original Grid module for Bitwig Studio 6.1.7 on Windows
x86-64. Revision 4 passed monophonic FX Grid registration, insertion, idle
silence, sine capture and loop playback in Bitwig through Patchbay.
Revision 5 enables Bitwig's native top and bottom panel gradients.
The four-by-two Grid panel uses dark knobs with light pointers and a raised
Loop button. The recorded stereo peaks shape abstract strands across a
continuous gray gradient. Revision 10 smooths shape changes during capture
and slowly animates the strands in proportion to Rate during playback. The
motion pauses at zero Rate, at Stop, or at the end of a one-shot. The detailed
inset retains the waveform, loop markers, heads and captured-length strip.
Revision 11 extends the Phase jack to the capture head. Revision 12 adds a
**Keep Pitch** checkbox in the Inspector. Robert confirmed the checkbox works
in his Windows Bitwig 6.1.7 session. Revision 13 adds **Capture One Cycle** in
the Inspector. Robert confirmed it works in a monophonic Grid and reported
an engine crash in a polyphonic Grid. Revision 15 shares one recording across
all voices. Robert reported the shared-buffer build working. The detailed
cold-recall and animation checks remain open.
See the [host test record](LIVE-TEST.md) for the test scope and remaining checks.

## Use

For a first take, wire `Button → Record` and `Button → NOT → Play` in a
monophonic FX Grid with audio at **In**. Leave **Phase** and **Rate** unpatched,
with Start at 0% and End at 100%. Turn the Button on to record, then off to
play. With separate buttons, turn Record off before turning Play on.

In a polyphonic Grid, hold a note while recording. The first processed
active voice supplies **In**, **Record** and the recording **Phase**, and
keeps the writer role until that voice stops. After recording, each voice
reads the same take using its own **Play**, **Rate** and **Phase**. If the
writer stops during a take, sequential or phase-addressed audio captured so
far stays available. An unfinished one-cycle take is discarded. A high
Record gate must fall before the next voice can start a new take.

| Jack or control | Behavior |
| --- | --- |
| **In / Out** | Stereo capture and playback. Out carries the buffer playback. |
| **Record** | A rising gate starts a new take. With Capture One Cycle off and Phase open, capture stops when the gate falls or the buffer reaches capacity. With Capture One Cycle off and Phase patched, Record writes into the selected region while the gate is high. Record takes priority over Play. |
| **Play** | A rising gate retriggers from the region start. Gate low stops. A gate held through recording requires a new rising edge. |
| **Rate** | A Grid signal of `1` is original speed, `0.5` is half speed and `2` is double speed. Unpatched defaults to `1`. Values are limited to `0–4`. Zero stops the head and fades the output; speed and pitch follow one another. Control jacks use the left lane of a stereo signal. |
| **Start / End** | Loop Start and Loop End select a region over the recorded length, or over the full capacity when recording by Phase. Defaults are 0% and 100%. The region also bounds one-shots. Coincident or inverted bounds select one frame at Start. |
| **Loop** | Repeats the region while Play is high. Off plays the region once per trigger. |
| **Phase** | A patched `0–1` signal selects where to write under Record or read under Play. `0` selects the region's first frame and `1` its last. Leave the jack open to use the internal playback head. |
| **Keep Pitch** | Inspector checkbox, off by default. With external Phase playback, it compensates for the selected region length. A half-length region plays twice per phase cycle and a quarter-length region four times. |
| **Capture One Cycle** | Inspector checkbox, off by default. A rising Record gate arms capture. Audio is written in time order from the next Phase wrap to just before the following wrap. The number of recorded frames sets the take length. |
| **Waveform** | Shows a peak overview with amber region bounds, a red recording head and a light playback head. Phase-addressed takes show the full buffer. In a polyphonic Grid the display follows Bitwig's last-voice selection. |

For transport sync, patch Grid **Transport** to **Phase** and use the same
phase ramp during Record and Play. To record in reverse and play forward,
route Transport through **Ø Reverse** while recording and use its direct
phase for playback. Each visit overwrites its position. Short steps interpolate
between input samples, while large jumps leave unvisited positions silent.
If Phase is disconnected during a phase-addressed take, writing pauses.
Internal playback of such a take traverses the selected part of the buffer
at Rate.

For a one-cycle take, enable **Capture One Cycle**, patch a continuously
wrapping Phasor or Transport signal to **Phase**, and hold Record through both
wraps. Capture ends at the second wrap, even if Record stays high. Release
Record and trigger Play to read the captured cycle with Phase. Use Start and
End at 0% and 100% to play the entire take. Releasing Record early or unplugging
Phase during capture discards the partial cycle. Cycles longer than capacity
are discarded at the capacity limit.

With **Keep Pitch** enabled, playback uses the duration of the full sequential
take or the region at the start of phase capture as its reference. Feed the
same transport phase during capture and playback to preserve the recorded
pitch after trimming. Playback restarts at Start when the incoming phase wraps,
so a region that does not divide the cycle evenly can end partway through its
last pass. The **Loop** button controls internal playback.

Capture is in-memory and the next take replaces it. Reopening creates an
empty buffer. Playback interpolates between samples and applies short
automatic fades on starts, stops and internal loop edges. Each module holds
up to 30 seconds of stereo audio, about 41 MiB at 44.1 kHz including the
phase-addressed occupancy map. Adding voices only allocates playback and
display state per voice. Preservation of a take when changing the Grid
voice mode depends on Bitwig's graph rebuild and has not been verified.

## Build and validate

Stable UUID `6f629158-354c-485b-bd97-d20d3728c41e`. Build with the
[Windows 6.1.7 compiler profile](../../docs/development.md#set-up-the-toolchain)
from the repository root.

```powershell
$inputs = 'local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json'
./.venv/Scripts/python.exe scripts/offline-device-matrix.py --compiler-inputs $inputs --only audio-buffer
./.venv/Scripts/python.exe scripts/build-device.py grid-modules/audio-buffer --compiler-inputs $inputs
./.venv/Scripts/python.exe scripts/workspace_status.py --require-builds
```

The module is written to `build/windows-6.1.7/Audio Buffer.bwmodule` in this
workspace. `build.py --probe --compiler-inputs <profile>` writes
`build/probes/Audio Buffer Stereo Probe.bwmodule` with a distinct UUID for
testing the same native signal boundaries without recording state.

The offline gate checks source safety, exact compiler/LLVM acceptance, byte
determinism, document roundtrip, native port metadata and panel bindings.
Bitwig 6.1.7's standalone module reader accepted the module and stereo probe. A standalone test
of the generated LLVM at 44.1 kHz checked stereo, 0.5×/1×/2×, retrigger, loop
length, phase addressing, a one-frame region, record priority and the capacity
limit. Phase capture tests check a stereo bar at 120 BPM, reverse capture,
bidirectional wraps, stationary writes and silence at unvisited positions.
Phase playback tests verify 2× and 4× compensation and the reference span of a
take recorded into a subregion.
The DSP stores stereo audio at the Grid's 4× rate and a compact map of written
frames for phase-addressed takes. The exact 6.1.7 compiler tests exercise
one shared take with independent polyphonic playheads, writer handoff,
one-cycle capture, and lossless decoding of the display packet.
See [the host test procedure](LIVE-TEST.md) for the remaining steps.
