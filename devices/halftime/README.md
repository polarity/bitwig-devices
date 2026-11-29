# Halftime

Halftime captures tempo-synced audio and plays it back at a different tape speed.

## Identity and controls

- Device name: `Halftime`
- Stable UUID: `a98f3a6d-978a-5aff-aa7a-6eb7ba3e3ac4`
- Surface: audio-to-audio `.bwdevice`
- Registry path: `devices/My Devices/Halftime.bwdevice`
- `Bars`: 1–5, native integer with five detents, default 1
- `Pitch`: -24–+24 ST, whole-semitone DSP/display quantization, default 0 ST
- `Fade`: 5–100 ms, default 20 ms
- `Mix`: 0–100%, default 100%

Pitch has labeled `-24`, `-12`, `0`, `+12`, and `+24` positions. Its active ring
starts at the 12 o'clock zero position and grows only after the value leaves
zero; the neutral state draws no active segment on either side. Bars has five
labeled positions and uses Bitwig's integer value component, rather than using
pointer sensitivity as a false quantization mechanism. Fade and Mix remain
continuous unipolar controls.

## DSP behavior

The Nitro component owns two channel-adaptive, 24-second banks. One bank
plays while the other records. Captures start and end on host bar boundaries.
The wet cycle spans `Bars / 2^(Pitch / 12)` project bars at a steady Pitch.
Playback uses four-point cubic Hermite interpolation.

The graph uses Bitwig 6.1.3 transport outputs 0 (Playing), 1 (Beat Time),
2 (Beats per Frame), and 9 (Bar Length). Beat Time and Bar Length are wired
as double-precision audio inputs. Capture follows the host's Beat Time
directly, and playback phase advances by elapsed host beats scaled by the
tape rate.

Stop, tempo or meter changes, and changes to Bars clear the capture. If
playback starts mid-bar, capture waits for the next bar. Dry audio passes
through until the first complete capture. A backward jump from the end of
one bar to the start of another is treated as a bar-aligned arranger repeat
when the elapsed beat distance matches one frame. Other seeks clear the
capture and wait for the next bar start.

At each wet loop boundary, a complete replacement starts at the same phase
in its own bar-aligned capture. Otherwise, the current bank repeats. Fade
blends the two banks after the boundary and ramps in the first wet signal.
Adjacent captures switch directly at unity speed. Mix 0% passes the input
exactly, and Mix 100% outputs wet once the first fade-in completes.

The 24-second limit applies to each bank. At 48 kHz stereo, both banks use about
18 MiB; at 192 kHz stereo, about 70 MiB. Five 4/4 bars fit down to 50 BPM. Below
that threshold, or for a longer time signature, the device remains dry instead
of truncating or losing sync.

## Build and validate

The [manifest](bitwig-project.json) targets Bitwig 6.1.3 on Windows x86-64. The build writes
`build/windows-6.1.3/Halftime.bwdevice` in this workspace. Follow the
[build and release guide](../../docs/development.md). The [experiment record](experiment.json)
identifies the artifact verified by the offline gate.
