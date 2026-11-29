# Key Quantizer

Status: Revision 3, offline-verified candidate for Windows x86-64, Bitwig Studio **6.1.7**.
Purpose: Quantize incoming bipolar modulation to the project key, a preset
scale, or twelve custom pitch classes. It does not record or generate motion.

## Use

1. Insert Key Quantizer alongside a modulation source such as an LFO.
2. Keep **Input** at zero and map a bipolar source to it with 100% depth.
3. Expand the modulator, as with the native LFO. **Global (Project)** is the
   default Scale source and follows the project key automatically. Choose a
   preset scale or Custom to use the manual Root instead.
4. Keep the destination frequency parameter at **C3**, then map Key Quantizer's
   arrow with a positive **60-semitone** modulation amount. Input zero now
   plays the selected tonic; do not retune the destination to that tonic too.

This calibration applies to frequency parameters whose modulation amount is
expressed in semitones, including suitable filter and EQ frequency controls.
Other destination centers or mapping depths change the resulting pitches;
the modulator cannot inspect or correct the destination's settings.

The compact 17-by-17 slot contains only the **KeyQuant** name, Input knob and
mapping arrow. The separate native **Detail** panel is 35-by-53 and contains
a larger Input control, POLY button, full-width scale menu, manual Root and
twelve custom-note switches. All controls are native; there is no shader or
in-slot page switch. The native expansion affordance comes from the root's
`detail_panel` reference to the owned Detail panel.

**POLY is enabled by default.** The Input parameter, quantizer core and mapping
source all support per-voice processing. A polyphonic upstream modulator can
drive Input independently for each voice, and the quantized output retains
that voice identity when mapped to a polyphonic destination. The parent device
must provide voices; an audio-effect context does not create voices by itself.
Scale, Root and custom-note settings are global controls broadcast to voices.
The native POLY button permits monophonic operation when wanted. Input zero is
centered on the project tonic in Global mode or the selected manual Root.

## Scales

The menu contains Global (Project), Chromatic, Major (Ionian), Dorian, Phrygian,
Lydian, Mixolydian, Minor (Aeolian), Locrian, Harmonic Minor, Melodic Minor
(ascending form), Major Pentatonic, Minor Pentatonic, Minor Blues, and Custom.

Global (Project) is the default. The host key-signature hash comes from transport
output 15 and is decoded with `KeySignature.setFromHash`. Project changes
update the scale without transport playback. No project restriction means
chromatic quantization.

The hash and integer controls use typed four-byte `i32` value ports, and the
custom-note switches use one-byte `i1` value ports, matching the native 6.1.7
descriptors. Revision 1 incorrectly described these value inputs as audio
channels with no event payload. Revision 2 corrects that metadata as well as
making the global selection visible in the expanded panel.

For Custom, expand the modulator and choose **Custom** in Scale source.
The twelve toggles are enabled in Custom mode. They select intervals relative
to Root and display the resulting absolute note names. Root changes transpose
the selection. The initial custom selection is Major. Turning every note off means Chromatic and shows
**Empty = Chromatic**. Root, scale, all twelve custom choices and the base input
value are persistent host parameters.

## Pitch contract

Input is a signed, unsmoothed percent parameter: -100% to +100%, default 0%.
Let `r` be the selected tonic's pitch class, 0 for C through 11 for B. Global
uses the root decoded from the project key; manual modes use Root. The desired
pitch is `r + 60 * clamp(x, -1, 1)` semitones above the destination's C3.
The DSP chooses the nearest allowed semitone in `r - 60 .. r + 60` and outputs
that C3-relative semitone offset divided by 60. Exact ties choose the lower
note. Finite out-of-range input is clamped; non-finite input means zero input.

Thus **input zero produces the selected tonic** in the preset/project scales.
C Major centers on C3; E-flat Minor centers on E-flat3; A Minor centers on A3.
Relative keys may share every allowed pitch class but still have different
centers. A Custom selection that excludes Root instead selects its nearest
allowed note. An empty Custom selection is chromatic around the manual Root.

The output includes the tonic offset, so it is deliberately not clipped to
+/-100%. In E-flat, output zero-input is +5%, and the full input sweep spans
-95% to +105%. This preserves all five octaves in both directions around the
tonic when the endpoint tonic belongs to the scale. Keep the destination on
**C3** and the mapping depth at **60 semitones**. The destination parameter's
own minimum and maximum still limit its audible range.

The output is bipolar and polyphonic by default. No bypass, polarity switch,
recording, smoothing or autonomous oscillator is provided. Reducing the incoming
modulation depth narrows the span around the tonic, without moving the tonic.

## Build and validation

The source-built document has stable UUID
`2ada2a61-a4b9-5bb0-981c-eb96d0602828`. The manifest declares the exact target;
no compatibility with another Bitwig release or macOS is claimed.

```powershell
$inputs = 'local/host-tools/windows-x86_64-bitwig-6.1.7/compiler-inputs.json'
.\scripts\preflight-device.ps1 modulators/key-quantizer -CompilerInputs $inputs
.\.venv\Scripts\python.exe scripts/offline-device-matrix.py --compiler-inputs $inputs --only key-quantizer
.\.venv\Scripts\python.exe scripts/build-device.py modulators/key-quantizer --compiler-inputs $inputs
.\.venv\Scripts\python.exe scripts/workspace_status.py --require-builds
```

Builder: `build.py`. Source: `key_quantizer.nitro`.
Output: `build/windows-6.1.7/Key Quantizer.bwmodulator`.
The builder compiles the readable source with the pinned 6.1.7 compiler,
embeds its raw-DEFLATE AST and writes the document with the pinned codec.
Shared modulator constructors live in `devices/common/modulator.py`.

The source-document gate runs independent musical reference tests and the
actual mono and polyphonic compiler-emitted LLVM, checks the exact embedded
AST and port signature,
then requires deterministic builds, document roundtrips and structural lints.
Tests cover every preset and root, custom transposition, sparse/empty scales,
continuous boundaries, ties, non-finite input, +/-60 limits, initial parameter
events and live key-hash updates. Four independently constructed voices process
different input ramps in full 1024-frame blocks, with guard checks and private
scale tables. Root capabilities, Input/core/output voice scopes and default
global-project selection are also checked. See `tests/test_key_quantizer.py`.

The authoritative current artifact hash and gate result are in
[`experiment.json`](experiment.json). The offline preview approximates native
controls; it is not a Bitwig screenshot. Offline tests do not establish host
registration, JIT acceptance, GUI interaction, target mapping or project recall.
Revision 1 loaded for Robert, who reported basic operation but an unusably
cramped GUI. Revision 3 has not had a host test; the separate
[host checklist](LIVE-TEST.md) covers expansion, per-voice mapping and cold
recall. See the
[repository workflow](../../docs/development.md) before a later export or host test.

## Updating from revision 1

The UUID and musical parameter identifiers remain stable. The new graph removes
the old Input/Scale view parameter and adds the native Detail panel and polyphonic
voice scopes. Relaunch through Patchbay after replacing the scanned file and
insert a **new modulator instance**; saved instances can retain the earlier
embedded graph. A new instance starts in Global (Project) mode with POLY enabled.
Existing manual Root/Scale parameter values are not forcibly overwritten.

## Pitch origin change in revision 3

Revision 2 already applied the project root to the allowed note set, but input
zero remained referenced to C3 and snapped to its nearest scale note. Robert
clarified that zero must instead play the project tonic. Revision 3 moves the
input origin and the quantization window to that tonic, including manual Root
modes, while keeping the output calibrated for a C3 destination. The UUID,
parameter IDs and source-document ABI remain unchanged. Reinsert the modulator
after relaunching through Patchbay to load the changed DSP.
